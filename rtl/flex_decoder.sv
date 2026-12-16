// PolarBear reproduction - flexible decoder (SC / SC-Flip / CRC-aided SCL)
// N=1024, P=64 semi-parallel, Qi=6 internal LLR, Qc=6 channel LLR,
// Lmax=4, Tmax=8, 8-bit saturating path metric, CRC-8 poly 0xD7.
// See docs/conventions.md for numerical conventions.
`timescale 1ns/1ps

module flex_decoder #(
    parameter integer NL   = 10,   // log2(N)
    parameter integer QI   = 6,    // internal LLR bits
    parameter integer QC   = 6,    // channel LLR bits
    parameter integer P    = 64,   // processing elements
    parameter integer NB   = 4,    // physical path banks (Lmax)
    parameter integer LMAX = 4,
    parameter integer TMAX = 8,
    parameter integer PMW  = 8
)(
    input  wire                 clk,
    input  wire                 rst_n,
    input  wire [1:0]           mode,        // 0:SC 1:SCF 2:SCL
    input  wire [1023:0]        frozen_mask, // 1 = frozen
    input  wire                 llr_valid,
    input  wire signed [QC-1:0] llr_in,
    output wire                 frame_ready,
    output reg  [1023:0]        bits_out,
    output reg                  out_valid,
    output reg                  crc_ok,
    output reg  [3:0]           attempts_used
);
    localparam integer N      = 1 << NL;
    localparam integer ROWS   = 37;
    localparam integer ROWB   = P * QI;      // 384
    localparam integer LBMEM  = 1344;        // padded left-buffer bitmap
    localparam integer LIM    = (1 << (QI-1)) - 1;

    localparam [1:0] MODE_SC  = 2'd0;
    localparam [1:0] MODE_SCF = 2'd1;
    localparam [1:0] MODE_SCL = 2'd2;

    localparam [1:0] PH_F = 2'd0;
    localparam [1:0] PH_G = 2'd1;
    localparam [1:0] PH_C = 2'd2;

    localparam [2:0] ST_IDLE = 3'd0;
    localparam [2:0] ST_LOAD = 3'd1;
    localparam [2:0] ST_RUN  = 3'd2;
    localparam [2:0] ST_FORK = 3'd3;
    localparam [2:0] ST_CHK  = 3'd4;

    // ---------------------------------------------------------------
    // Helper functions
    // ---------------------------------------------------------------
    function automatic [5:0] base_row(input [3:0] s);
        begin
            case (s)
                4'd10: base_row = 6'd0;
                4'd9 : base_row = 6'd16;
                4'd8 : base_row = 6'd24;
                4'd7 : base_row = 6'd28;
                4'd6 : base_row = 6'd30;
                4'd5 : base_row = 6'd31;
                4'd4 : base_row = 6'd32;
                4'd3 : base_row = 6'd33;
                4'd2 : base_row = 6'd34;
                4'd1 : base_row = 6'd35;
                4'd0 : base_row = 6'd36;
                default: base_row = 6'd0;
            endcase
        end
    endfunction

    function automatic integer lb_off(input integer s);
        begin
            case (s)
                1 : lb_off = 0;
                2 : lb_off = 64;
                3 : lb_off = 128;
                4 : lb_off = 192;
                5 : lb_off = 256;
                6 : lb_off = 320;
                7 : lb_off = 384;
                8 : lb_off = 448;
                9 : lb_off = 576;
                10: lb_off = 832;
                default: lb_off = 0;
            endcase
        end
    endfunction

    // Sized (synthesis-friendly) min-sum nodes for QI=6 signed LLRs
    function automatic signed [QI-1:0] f_val(input signed [QI-1:0] a,
                                              input signed [QI-1:0] b);
        reg [QI-1:0] ma, mb, mm;
        reg sreg;
        begin
            ma = a[QI-1] ? (~a + 6'd1) : a;
            mb = b[QI-1] ? (~b + 6'd1) : b;
            mm = (ma < mb) ? ma : mb;
            sreg = a[QI-1] ^ b[QI-1];
            f_val = sreg ? (~mm + 6'd1) : mm;
        end
    endfunction

    function automatic signed [QI-1:0] g_val(input signed [QI-1:0] a,
                                              input signed [QI-1:0] b,
                                              input u);
        reg signed [QI:0] sa, sb, ss;
        begin
            sa = {a[QI-1], a};
            sb = {b[QI-1], b};
            ss = sb + (u ? -sa : sa);
            if (ss > 7'sd31)      g_val = 6'sd31;
            else if (ss < -7'sd31) g_val = -6'sd31;
            else                   g_val = ss[QI-1:0];
        end
    endfunction

    function automatic [7:0] crc8_step(input [7:0] reg_in, input bit_in);
        reg fb;
        reg [7:0] r;
        begin
            fb = reg_in[7] ^ bit_in;
            r  = {reg_in[6:0], 1'b0};
            if (fb) r = r ^ 8'hD7;
            crc8_step = r;
        end
    endfunction

    // ---------------------------------------------------------------
    // Top-level control state
    // ---------------------------------------------------------------
    reg [2:0]  state;
    reg [1:0]  mode_r;
    reg [1023:0] frozen_r;
    reg        crc_en;
    reg [10:0] beat_cnt;
    reg [ROWB-1:0] row_buf;

    // decoder state
    reg [3:0]  cur_level;
    reg [4:0]  chunk;
    reg [1:0]  phase [1:NL];
    reg [10:0] leaf_cnt;
    reg [3:0]  attempt;
    reg [9:0]  flip_idx;
    reg [10:0] first_idx;   // first non-frozen bit index (latency-saving skip)
    reg        fork_after_right;
    reg [2:0]  n_paths;

    // per-path state (bank 0..NB-1)
    // LLR memory rows are declared per bank inside generate g_mem
    reg [ROWB-1:0] wr_row_data [0:NB-1];
    wire load_row_we;
    wire [5:0] load_row_idx;
    wire [ROWB-1:0] row_next_w;
    reg [LBMEM-1:0] lbmem [0:NB-1];          // left partial-sum buffers
    reg [1023:0] uvec [0:NB-1];              // estimated u vector
    reg [7:0]  crc_r [0:NB-1];
    reg [PMW-1:0] pm [0:NB-1];

    // SCF sorter (TMAX-1 = 7 entries)
    localparam integer NE = TMAX - 1;
    reg [QI-1:0] s_mag [0:NE-1];
    reg [9:0]    s_idx [0:NE-1];
    reg          s_vld [0:NE-1];

    assign frame_ready = (state == ST_IDLE);

    // ---------------------------------------------------------------
    // Memory read ports (per bank)
    // ---------------------------------------------------------------
    reg [5:0]  row_a_idx, row_b_idx, row_w_idx, chunks_total;
    reg [6:0]  lane_active;
    reg [8:0]  shift_amt;
    reg [10:0] hsize;
    always @(*) begin
        hsize = 11'd1 << (cur_level - 4'd1);
        if (cur_level >= 7) begin
            chunks_total = {2'b00, hsize[9:6]};           // hsize / 64, >=1
            row_a_idx = base_row(cur_level) + {1'b0, chunk};
            row_b_idx = base_row(cur_level) + {2'b00, hsize[9:6]} + {1'b0, chunk};
            row_w_idx = base_row(cur_level - 4'd1) + {1'b0, chunk};
            lane_active = 7'd64;
            shift_amt = 9'd0;
        end else begin
            chunks_total = 6'd1;
            row_a_idx = base_row(cur_level);
            row_b_idx = base_row(cur_level);
            row_w_idx = base_row(cur_level - 4'd1);
            lane_active = {1'b0, hsize[5:0]};
            shift_amt = {3'b000, hsize[5:0]} * 9'd6;
        end
    end

    wire [ROWB-1:0] bank_ra [0:NB-1];
    wire [ROWB-1:0] bank_rb [0:NB-1];
    wire [ROWB-1:0] mem_flat [0:NB*ROWS-1];

    genvar gb, gr;
    generate
        for (gb = 0; gb < NB; gb = gb + 1) begin : g_mem
            reg [ROWB-1:0] mrow [0:ROWS-1];
            reg [ROWB-1:0] ra_r;
            reg [ROWB-1:0] rb_r;
            integer ii;
            always @(*) ra_r = mrow[row_a_idx];
            always @(*) rb_r = mrow[row_b_idx];
            assign bank_ra[gb] = ra_r;
            assign bank_rb[gb] = rb_r;
            for (gr = 0; gr < ROWS; gr = gr + 1) begin : g_exp
                assign mem_flat[gb*ROWS + gr] = mrow[gr];
            end
            always @(posedge clk) begin
                if (state == ST_FORK && (gb < new_n_paths)) begin
                    case (sel_src[gb])
                        2'd0: for (ii = 0; ii < ROWS; ii = ii + 1) mrow[ii] <= mem_flat[0*ROWS + ii];
                        2'd1: for (ii = 0; ii < ROWS; ii = ii + 1) mrow[ii] <= mem_flat[1*ROWS + ii];
                        2'd2: for (ii = 0; ii < ROWS; ii = ii + 1) mrow[ii] <= mem_flat[2*ROWS + ii];
                        2'd3: for (ii = 0; ii < ROWS; ii = ii + 1) mrow[ii] <= mem_flat[3*ROWS + ii];
                    endcase
                end else if (state == ST_RUN && (gb < n_paths)) begin
                    for (ii = 0; ii < ROWS; ii = ii + 1) begin
                        if (row_w_idx == ii) mrow[ii] <= wr_row_data[gb];
                    end
                end else if (gb == 0 && load_row_we) begin
                    for (ii = 0; ii < ROWS; ii = ii + 1) begin
                        if (load_row_idx == ii) mrow[ii] <= row_next_w;
                    end
                end
            end
        end
    endgenerate

    wire [ROWB-1:0] bank_rb_act [0:NB-1];
    generate
        for (gb = 0; gb < NB; gb = gb + 1) begin : g_rbact
            assign bank_rb_act[gb] = (shift_amt == 0) ? bank_rb[gb]
                                                      : (bank_rb[gb] >> shift_amt);
        end
    endgenerate

    // ---------------------------------------------------------------
    // FORK sorting combinational logic (SCL)
    // ---------------------------------------------------------------
    reg signed [QI-1:0] fork_llr [0:NB-1];
    reg [PMW+1:0] cand_pm [0:2*LMAX-1];
    reg [2:0]     cand_idx [0:2*LMAX-1];
    reg           cand_used [0:2*LMAX-1];
    reg [2:0]     new_n_paths;
    reg [1:0]     sel_src [0:NB-1];
    reg           sel_bit [0:NB-1];
    reg [PMW-1:0] sel_pm  [0:NB-1];

    integer ci_s, slot_s, bb_s, rank_s, best_s;
    integer hard_v, mag_v, inc_v, c_pm;
    always @(*) begin
        hard_v = 0; mag_v = 0; inc_v = 0; c_pm = 0; new_n_paths = 3'd1; best_s = 0;
        for (rank_s = 0; rank_s < NB; rank_s = rank_s + 1) begin
            sel_src[rank_s] = 2'd0; sel_bit[rank_s] = 1'b0; sel_pm[rank_s] = {PMW{1'b0}};
        end
        // build 2*L candidates
        for (ci_s = 0; ci_s < 2*LMAX; ci_s = ci_s + 1) begin
            cand_pm[ci_s] = 11'h7FF;
            cand_idx[ci_s] = ci_s[2:0];
            cand_used[ci_s] = 1'b0;
        end
        for (slot_s = 0; slot_s < NB; slot_s = slot_s + 1) begin
            if (slot_s < n_paths) begin
                hard_v = (fork_llr[slot_s] < 0) ? 1 : 0;
                mag_v  = (fork_llr[slot_s] < 0) ? -fork_llr[slot_s] : fork_llr[slot_s];
                for (bb_s = 0; bb_s < 2; bb_s = bb_s + 1) begin
                    inc_v = (bb_s == hard_v) ? 0 : mag_v;
                    c_pm  = pm[slot_s] + inc_v;
                    if (c_pm > 255) c_pm = 255;
                    cand_pm[2*slot_s + bb_s]  = c_pm[PMW+1:0];
                    cand_idx[2*slot_s + bb_s] = (2*slot_s + bb_s);
                end
            end
        end
        new_n_paths = (2*n_paths < LMAX) ? (2*n_paths) : LMAX;
        for (rank_s = 0; rank_s < NB; rank_s = rank_s + 1) begin
            sel_src[rank_s] = 2'd0;
            sel_bit[rank_s] = 1'b0;
            sel_pm[rank_s]  = {PMW{1'b0}};
        end
        for (rank_s = 0; rank_s < LMAX; rank_s = rank_s + 1) begin
            best_s = -1;
            for (ci_s = 0; ci_s < 2*LMAX; ci_s = ci_s + 1) begin
                if (!cand_used[ci_s]) begin
                    if (best_s < 0 ||
                        cand_pm[ci_s] < cand_pm[best_s] ||
                        (cand_pm[ci_s] == cand_pm[best_s] &&
                         cand_idx[ci_s] < cand_idx[best_s])) begin
                        best_s = ci_s;
                    end
                end
            end
            if (best_s >= 0) begin
                cand_used[best_s] = 1'b1;
                if (rank_s < new_n_paths) begin
                    sel_src[rank_s] = best_s[2:1];
                    sel_bit[rank_s] = best_s[0];
                    sel_pm[rank_s]  = cand_pm[best_s][PMW-1:0];
                end
            end
        end
    end

    // ---------------------------------------------------------------
    // Path source muxes for FORK (source bank selection)
    // ---------------------------------------------------------------
    reg [LBMEM-1:0] lb_eff [0:NB-1];
    reg [1023:0]    u_src_mux [0:NB-1];
    reg [7:0]       crc_src_mux [0:NB-1];
    integer slot_m;
    always @(*) begin
        for (slot_m = 0; slot_m < NB; slot_m = slot_m + 1) begin
            if (state == ST_FORK) begin
                case (sel_src[slot_m])
                    2'd0: begin lb_eff[slot_m] = lbmem[0]; u_src_mux[slot_m] = uvec[0]; crc_src_mux[slot_m] = crc_r[0]; end
                    2'd1: begin lb_eff[slot_m] = lbmem[1]; u_src_mux[slot_m] = uvec[1]; crc_src_mux[slot_m] = crc_r[1]; end
                    2'd2: begin lb_eff[slot_m] = lbmem[2]; u_src_mux[slot_m] = uvec[2]; crc_src_mux[slot_m] = crc_r[2]; end
                    default: begin lb_eff[slot_m] = lbmem[3]; u_src_mux[slot_m] = uvec[3]; crc_src_mux[slot_m] = crc_r[3]; end
                endcase
            end else begin
                lb_eff[slot_m] = lbmem[slot_m];
                u_src_mux[slot_m] = uvec[slot_m];
                crc_src_mux[slot_m] = crc_r[slot_m];
            end
        end
    end

    // ---------------------------------------------------------------
    // Cascade wires: r_l (completed node at level l) for each path
    // ---------------------------------------------------------------
    // br_bit per path (right-leaf decision bit that completes a node)
    reg br_norm; // SC/SCF decision bit
    wire signed [QI-1:0] leaf_llr0;
    wire hard0;
    wire is_frz;
    wire flip_now;
    wire dec_bit0;
    assign is_frz = frozen_r[leaf_cnt];
    assign hard0 = (leaf_llr0 < 0);
    assign flip_now = (mode_r == MODE_SCF) && (attempt > 1) && (leaf_cnt == {1'b0, flip_idx});
    assign dec_bit0 = is_frz ? 1'b0 : (hard0 ^ flip_now);

    reg br_path [0:NB-1];
    integer slot_b;
    always @(*) begin
        for (slot_b = 0; slot_b < NB; slot_b = slot_b + 1) begin
            if (state == ST_FORK)
                br_path[slot_b] = sel_bit[slot_b];
            else if (mode_r == MODE_SCL)
                br_path[slot_b] = 1'b0;         // SCL normal leaf completion is frozen only
            else
                br_path[slot_b] = (slot_b == 0) ? dec_bit0 : 1'b0;
        end
    end

    wire [1023:0] casc [0:NB-1][1:NL];
    genvar gp, gl;
    generate
        for (gb = 0; gb < NB; gb = gb + 1) begin : g_casc
            assign casc[gb][1] = {{1022{1'b0}}, br_path[gb],
                                  (lb_eff[gb][0] ^ br_path[gb])};
            for (gl = 2; gl <= NL; gl = gl + 1) begin : g_lvl
                localparam integer HH = 1 << (gl - 1);
                localparam integer OFF = (gl == 2) ? 64 :
                                         (gl == 3) ? 128 :
                                         (gl == 4) ? 192 :
                                         (gl == 5) ? 256 :
                                         (gl == 6) ? 320 :
                                         (gl == 7) ? 384 :
                                         (gl == 8) ? 448 :
                                         (gl == 9) ? 576 : 832;
                assign casc[gb][gl][HH-1:0]       = casc[gb][gl-1][HH-1:0] ^
                                                    lb_eff[gb][OFF +: HH];
                assign casc[gb][gl][2*HH-1:HH]    = casc[gb][gl-1][HH-1:0];
                if (2*HH < 1024) begin : g_pad
                    assign casc[gb][gl][1023:2*HH] = 0;
                end
            end
        end
    endgenerate

    // stop level: first ancestor phase==G among l=2..NL
    reg [3:0] stop_l;
    reg       root_done;
    integer ci_st;
    always @(*) begin
        stop_l = 4'd0;
        for (ci_st = 2; ci_st <= NL; ci_st = ci_st + 1) begin
            if (stop_l == 0 && phase[ci_st] == PH_G) stop_l = ci_st[3:0];
        end
        root_done = (stop_l == 0);
    end

    // ---------------------------------------------------------------
    // PE array (per bank, per lane)
    // ---------------------------------------------------------------
    wire signed [QI-1:0] pe_f [0:NB-1][0:P-1];
    wire signed [QI-1:0] pe_g [0:NB-1][0:P-1];
    wire signed [QI-1:0] pe_out [0:NB-1][0:P-1];
    reg  [63:0] u64 [0:NB-1];     // 64 u-bits per bank for g

    wire is_g;
    assign is_g = (phase[cur_level] == PH_G);

    // u-bit chunk read from lbmem
    integer slot_u;
    always @(*) begin
        for (slot_u = 0; slot_u < NB; slot_u = slot_u + 1)
            u64[slot_u] = 64'd0;
        case (cur_level)
            1 : for (slot_u=0; slot_u<NB; slot_u=slot_u+1) u64[slot_u] = lb_eff[slot_u][0 +: 64];
            2 : for (slot_u=0; slot_u<NB; slot_u=slot_u+1) u64[slot_u] = lb_eff[slot_u][64 +: 64];
            3 : for (slot_u=0; slot_u<NB; slot_u=slot_u+1) u64[slot_u] = lb_eff[slot_u][128 +: 64];
            4 : for (slot_u=0; slot_u<NB; slot_u=slot_u+1) u64[slot_u] = lb_eff[slot_u][192 +: 64];
            5 : for (slot_u=0; slot_u<NB; slot_u=slot_u+1) u64[slot_u] = lb_eff[slot_u][256 +: 64];
            6 : for (slot_u=0; slot_u<NB; slot_u=slot_u+1) u64[slot_u] = lb_eff[slot_u][320 +: 64];
            7 : for (slot_u=0; slot_u<NB; slot_u=slot_u+1) u64[slot_u] = lb_eff[slot_u][384 +: 64];
            8 : begin
                for (slot_u=0; slot_u<NB; slot_u=slot_u+1) begin
                    case (chunk[0])
                        1'b0: u64[slot_u] = lb_eff[slot_u][448 +: 64];
                        1'b1: u64[slot_u] = lb_eff[slot_u][512 +: 64];
                    endcase
                end
            end
            9 : begin
                for (slot_u=0; slot_u<NB; slot_u=slot_u+1) begin
                    case (chunk[1:0])
                        2'd0: u64[slot_u] = lb_eff[slot_u][576 +: 64];
                        2'd1: u64[slot_u] = lb_eff[slot_u][640 +: 64];
                        2'd2: u64[slot_u] = lb_eff[slot_u][704 +: 64];
                        2'd3: u64[slot_u] = lb_eff[slot_u][768 +: 64];
                    endcase
                end
            end
            10: begin
                for (slot_u=0; slot_u<NB; slot_u=slot_u+1) begin
                    case (chunk[2:0])
                        3'd0: u64[slot_u] = lb_eff[slot_u][832 +: 64];
                        3'd1: u64[slot_u] = lb_eff[slot_u][896 +: 64];
                        3'd2: u64[slot_u] = lb_eff[slot_u][960 +: 64];
                        3'd3: u64[slot_u] = lb_eff[slot_u][1024 +: 64];
                        3'd4: u64[slot_u] = lb_eff[slot_u][1088 +: 64];
                        3'd5: u64[slot_u] = lb_eff[slot_u][1152 +: 64];
                        3'd6: u64[slot_u] = lb_eff[slot_u][1216 +: 64];
                        3'd7: u64[slot_u] = lb_eff[slot_u][1280 +: 64];
                    endcase
                end
            end
            default: ;
        endcase
    end

    generate
        for (gb = 0; gb < NB; gb = gb + 1) begin : g_pe_bank
            for (gp = 0; gp < P; gp = gp + 1) begin : g_pe_lane
                wire signed [QI-1:0] av = bank_ra[gb][gp*QI +: QI];
                wire signed [QI-1:0] bv = bank_rb_act[gb][gp*QI +: QI];
                assign pe_f[gb][gp] = f_val(av, bv);
                assign pe_g[gb][gp] = g_val(av, bv, u64[gb][gp]);
                assign pe_out[gb][gp] = is_g ? pe_g[gb][gp] : pe_f[gb][gp];
            end
        end
    endgenerate
    assign leaf_llr0 = pe_out[0][0];

    // write row data assembly (only active lanes)
    integer slot_w, ci_w;
    always @(*) begin
        for (slot_w = 0; slot_w < NB; slot_w = slot_w + 1) begin
            wr_row_data[slot_w] = {ROWB{1'b0}};
            for (ci_w = 0; ci_w < P; ci_w = ci_w + 1) begin
                if (ci_w < lane_active)
                    wr_row_data[slot_w][ci_w*QI +: QI] = pe_out[slot_w][ci_w];
            end
        end
    end

    // ---------------------------------------------------------------
    // Sorter insertion (combinational next state for SCF)
    // ---------------------------------------------------------------
    reg [QI-1:0] s_mag_n [0:NE-1];
    reg [9:0]    s_idx_n [0:NE-1];
    reg          s_vld_n [0:NE-1];
    integer ins_pos, kk_s;
    reg [QI-1:0] new_mag;
    always @(*) begin
        new_mag = (leaf_llr0 < 0) ? -leaf_llr0 : leaf_llr0;
        ins_pos = NE;
        for (kk_s = NE-1; kk_s >= 0; kk_s = kk_s - 1) begin
            if (!s_vld[kk_s] || (new_mag < s_mag[kk_s])) ins_pos = kk_s;
        end
        for (kk_s = 0; kk_s < NE; kk_s = kk_s + 1) begin
            s_mag_n[kk_s] = s_mag[kk_s];
            s_idx_n[kk_s] = s_idx[kk_s];
            s_vld_n[kk_s] = s_vld[kk_s];
        end
        if (ins_pos < NE) begin
            for (kk_s = NE-1; kk_s > 0; kk_s = kk_s - 1) begin
                if (kk_s > ins_pos) begin
                    s_mag_n[kk_s] = s_mag[kk_s-1];
                    s_idx_n[kk_s] = s_idx[kk_s-1];
                    s_vld_n[kk_s] = s_vld[kk_s-1];
                end
            end
            s_mag_n[ins_pos] = new_mag;
            s_idx_n[ins_pos] = leaf_cnt[9:0];
            s_vld_n[ins_pos] = 1'b1;
        end
    end

    // ---------------------------------------------------------------
    // Fork next-state combinational (lb / uvec)
    // ---------------------------------------------------------------
    reg [LBMEM-1:0] lb_next_fork [0:NB-1];
    reg [1023:0]    u_next_fork  [0:NB-1];
    integer slot_lf;
    always @(*) begin
        for (slot_lf = 0; slot_lf < NB; slot_lf = slot_lf + 1) begin
            lb_next_fork[slot_lf] = lb_eff[slot_lf];
            u_next_fork[slot_lf]  = u_src_mux[slot_lf];
            if (slot_lf < new_n_paths) begin
                u_next_fork[slot_lf][leaf_cnt] = sel_bit[slot_lf];
                if (!fork_after_right) begin
                    lb_next_fork[slot_lf][0] = sel_bit[slot_lf];
                end else begin
                    if (stop_l != 0) begin
                        case (stop_l)
                            4'd2 : lb_next_fork[slot_lf][64  +: 2]   = casc[slot_lf][1][1:0];
                            4'd3 : lb_next_fork[slot_lf][128 +: 4]   = casc[slot_lf][2][3:0];
                            4'd4 : lb_next_fork[slot_lf][192 +: 8]   = casc[slot_lf][3][7:0];
                            4'd5 : lb_next_fork[slot_lf][256 +: 16]  = casc[slot_lf][4][15:0];
                            4'd6 : lb_next_fork[slot_lf][320 +: 32]  = casc[slot_lf][5][31:0];
                            4'd7 : lb_next_fork[slot_lf][384 +: 64]  = casc[slot_lf][6][63:0];
                            4'd8 : lb_next_fork[slot_lf][448 +: 128] = casc[slot_lf][7][127:0];
                            4'd9 : lb_next_fork[slot_lf][576 +: 256] = casc[slot_lf][8][255:0];
                            4'd10: lb_next_fork[slot_lf][832 +: 512] = casc[slot_lf][9][511:0];
                            default: ;
                        endcase
                    end
                end
            end
        end
    end

    // ---------------------------------------------------------------
    // Final path selection (SCL)
    // ---------------------------------------------------------------
    reg [1:0] final_sel;
    reg       final_crcok;
    reg [PMW:0] best_pm_c; reg [1:0] best_idx_c; reg best_found_c;
    reg [PMW:0] best_pm_a; reg [1:0] best_idx_a; reg best_found_a;
    integer slot_f;
    always @(*) begin
        best_pm_c = 11'h7FF; best_idx_c = 0; best_found_c = 0;
        best_pm_a = 11'h7FF; best_idx_a = 0; best_found_a = 0;
        for (slot_f = 0; slot_f < NB; slot_f = slot_f + 1) begin
            if (slot_f < n_paths) begin
                // all-pass fallback
                if (!best_found_a || pm[slot_f] < best_pm_a ||
                    (pm[slot_f] == best_pm_a && slot_f < best_idx_a)) begin
                    best_pm_a = pm[slot_f]; best_idx_a = slot_f[1:0]; best_found_a = 1;
                end
                if (crc_r[slot_f] == 8'h00) begin
                    if (!best_found_c || pm[slot_f] < best_pm_c ||
                        (pm[slot_f] == best_pm_c && slot_f < best_idx_c)) begin
                        best_pm_c = pm[slot_f]; best_idx_c = slot_f[1:0]; best_found_c = 1;
                    end
                end
            end
        end
        if (best_found_c) begin
            final_sel = best_idx_c; final_crcok = 1'b1;
        end else begin
            final_sel = best_idx_a; final_crcok = 1'b0;
        end
    end

    // ---------------------------------------------------------------
    // Memory updates (row storage) per bank
    // ---------------------------------------------------------------
    assign load_row_we = (state == ST_LOAD) && llr_valid && (beat_cnt[5:0] == 6'd63);
    assign load_row_idx = beat_cnt[9:6];

    // load row assembly: include current beat at lane beat_cnt[5:0]
    reg [ROWB-1:0] row_next_r;
    always @(*) begin
        row_next_r = row_buf;
        if (llr_valid)
            row_next_r[beat_cnt[5:0]*QC +: QC] = llr_in;
    end
    assign row_next_w = row_next_r;

    // ---------------------------------------------------------------
    // Main sequential FSM
    // ---------------------------------------------------------------
    integer pp;
    reg need_leaf_upd;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= ST_IDLE;
            mode_r <= MODE_SC;
            frozen_r <= {1024{1'b0}};
            crc_en <= 1'b0;
            beat_cnt <= 11'd0;
            row_buf <= {ROWB{1'b0}};
            cur_level <= NL;
            chunk <= 5'd0;
            leaf_cnt <= 11'd0;
            attempt <= 4'd0;
            flip_idx <= 10'd0;
            first_idx <= 11'd1024;
            fork_after_right <= 1'b0;
            n_paths <= 3'd1;
            out_valid <= 1'b0;
            crc_ok <= 1'b0;
            attempts_used <= 4'd0;
            bits_out <= {1024{1'b0}};
            for (pp = 0; pp < NB; pp = pp + 1) begin
                lbmem[pp] <= {LBMEM{1'b0}};
                uvec[pp] <= {1024{1'b0}};
                crc_r[pp] <= 8'h00;
                pm[pp] <= {PMW{1'b0}};
                fork_llr[pp] <= {QI{1'b0}};
            end
            for (pp = 1; pp <= NL; pp = pp + 1) phase[pp] <= PH_F;
            for (pp = 0; pp < NE; pp = pp + 1) begin
                s_mag[pp] <= {QI{1'b0}};
                s_idx[pp] <= 10'd0;
                s_vld[pp] <= 1'b0;
            end
        end else begin
            out_valid <= 1'b0;

            case (state)
            // -------------------------------------------------------
            ST_IDLE: begin
                if (llr_valid) begin
                    // first beat accepted
                    mode_r <= mode;
                    frozen_r <= frozen_mask;
                    crc_en <= (mode != MODE_SC);
                    cur_level <= NL;
                    chunk <= 5'd0;
                    beat_cnt <= 11'd1;
                    row_buf <= {ROWB{1'b0}};
                    row_buf[0 +: QC] <= llr_in;
                    for (pp = 0; pp < NB; pp = pp + 1) begin
                        lbmem[pp] <= {LBMEM{1'b0}};
                        uvec[pp] <= {1024{1'b0}};
                        crc_r[pp] <= 8'h00;
                        pm[pp] <= {PMW{1'b0}};
                    end
                    for (pp = 1; pp <= NL; pp = pp + 1) phase[pp] <= PH_F;
                    for (pp = 0; pp < NE; pp = pp + 1) begin
                        s_vld[pp] <= 1'b0;
                        s_mag[pp] <= {QI{1'b0}};
                        s_idx[pp] <= 10'd0;
                    end
                    attempt <= 4'd1;
                    flip_idx <= 10'd0;
                    first_idx <= (frozen_mask[0] == 1'b0) ? 11'd0 : 11'd1024;
                    leaf_cnt <= 11'd0;
                    n_paths <= 3'd1;
                    state <= ST_LOAD;
                end
            end

            // -------------------------------------------------------
            ST_LOAD: begin
                if (llr_valid) begin
                    if (first_idx == 11'd1024 && frozen_r[beat_cnt[9:0]] == 1'b0)
                        first_idx <= beat_cnt;
                    row_buf[beat_cnt[5:0]*QC +: QC] <= llr_in;
                    if (beat_cnt == N-1) begin
                        // last beat: also writes row 15 via load_row_we path? handled below
                        beat_cnt <= beat_cnt + 1;
                        state <= ST_RUN;
                        cur_level <= NL;
                        chunk <= 5'd0;
                        leaf_cnt <= 11'd0;
                        phase[NL] <= PH_F;
                    end else begin
                        beat_cnt <= beat_cnt + 1;
                    end
                end
            end

            // -------------------------------------------------------
            ST_RUN: begin
                if (chunk == (chunks_total - 1)) begin
                    // end of this chunk = op completion
                    chunk <= 5'd0;
                    if (!is_g) begin
                        // ---------------- F completion ------------
                        if (cur_level == 1) begin
                            // left leaf decision
                            if (mode_r == MODE_SCL && !is_frz) begin
                                // pause to FORK
                                for (pp = 0; pp < NB; pp = pp + 1)
                                    if (pp < n_paths) fork_llr[pp] <= pe_out[pp][0];
                                fork_after_right <= 1'b0;
                                state <= ST_FORK;
                            end else begin
                                // immediate (SC/SCF or frozen SCL)
                                uvec[0][leaf_cnt] <= dec_bit0;
                                lbmem[0][0] <= dec_bit0; // lb[1] bit0
                                if (mode_r == MODE_SCL)
                                    for (pp = 0; pp < NB; pp = pp + 1)
                                        if (pp < n_paths) begin uvec[pp][leaf_cnt] <= 1'b0; lbmem[pp][0] <= 1'b0; end
                                if (crc_en && !is_frz) crc_r[0] <= crc8_step(crc_r[0], dec_bit0);
                                if (mode_r == MODE_SCF && attempt == 4'd1 && !is_frz) begin
                                    for (pp = 0; pp < NE; pp = pp + 1) begin
                                        s_mag[pp] <= s_mag_n[pp];
                                        s_idx[pp] <= s_idx_n[pp];
                                        s_vld[pp] <= s_vld_n[pp];
                                    end
                                end
                                leaf_cnt <= leaf_cnt + 11'd1;
                                phase[1] <= PH_G;
                                cur_level <= 4'd1;
                            end
                        end else begin
                            if ((leaf_cnt + (11'd1 << (cur_level - 4'd1))) <= first_idx) begin
                                // latency-saving skip: left child subtree all frozen (< first_idx)
                                leaf_cnt <= leaf_cnt + (11'd1 << (cur_level - 4'd1));
                                for (pp = 0; pp < NB; pp = pp + 1) begin
                                    if (pp < n_paths) begin
                                        case (cur_level)
                                            4'd2 : lbmem[pp][64  +: 2]   <= 2'd0;
                                            4'd3 : lbmem[pp][128 +: 4]   <= 4'd0;
                                            4'd4 : lbmem[pp][192 +: 8]   <= 8'd0;
                                            4'd5 : lbmem[pp][256 +: 16]  <= 16'd0;
                                            4'd6 : lbmem[pp][320 +: 32]  <= 32'd0;
                                            4'd7 : lbmem[pp][384 +: 64]  <= 64'd0;
                                            4'd8 : lbmem[pp][448 +: 128] <= 128'd0;
                                            4'd9 : lbmem[pp][576 +: 256] <= 256'd0;
                                            4'd10: lbmem[pp][832 +: 512] <= 512'd0;
                                            default: ;
                                        endcase
                                    end
                                end
                                phase[cur_level] <= PH_G;
                                // stay at cur_level: g op runs next cycle
                            end else begin
                                phase[cur_level] <= PH_G;
                                cur_level <= cur_level - 4'd1;
                                phase[cur_level - 4'd1] <= PH_F;
                            end
                        end
                    end else begin
                        // ---------------- G completion ------------
                        if (cur_level == 1) begin
                            // right leaf decision
                            if (mode_r == MODE_SCL && !is_frz) begin
                                for (pp = 0; pp < NB; pp = pp + 1)
                                    if (pp < n_paths) fork_llr[pp] <= pe_out[pp][0];
                                fork_after_right <= 1'b1;
                                state <= ST_FORK;
                            end else begin
                                // immediate right leaf
                                if (mode_r == MODE_SCL) begin
                                    for (pp = 0; pp < NB; pp = pp + 1) begin
                                        if (pp < n_paths) begin
                                            uvec[pp][leaf_cnt] <= 1'b0;
                                            if (stop_l != 0) begin
                                                case (stop_l)
                                                    4'd2 : lbmem[pp][64  +: 2]   <= casc[pp][1][1:0];
                                                    4'd3 : lbmem[pp][128 +: 4]   <= casc[pp][2][3:0];
                                                    4'd4 : lbmem[pp][192 +: 8]   <= casc[pp][3][7:0];
                                                    4'd5 : lbmem[pp][256 +: 16]  <= casc[pp][4][15:0];
                                                    4'd6 : lbmem[pp][320 +: 32]  <= casc[pp][5][31:0];
                                                    4'd7 : lbmem[pp][384 +: 64]  <= casc[pp][6][63:0];
                                                    4'd8 : lbmem[pp][448 +: 128] <= casc[pp][7][127:0];
                                                    4'd9 : lbmem[pp][576 +: 256] <= casc[pp][8][255:0];
                                                    4'd10: lbmem[pp][832 +: 512] <= casc[pp][9][511:0];
                                                    default: ;
                                                endcase
                                            end
                                        end
                                    end
                                end else begin
                                    uvec[0][leaf_cnt] <= dec_bit0;
                                    if (crc_en && !is_frz) crc_r[0] <= crc8_step(crc_r[0], dec_bit0);
                                    if (mode_r == MODE_SCF && attempt == 4'd1 && !is_frz) begin
                                        for (pp = 0; pp < NE; pp = pp + 1) begin
                                            s_mag[pp] <= s_mag_n[pp];
                                            s_idx[pp] <= s_idx_n[pp];
                                            s_vld[pp] <= s_vld_n[pp];
                                        end
                                    end
                                    if (stop_l != 0) begin
                                        case (stop_l)
                                            4'd2 : lbmem[0][64  +: 2]   <= casc[0][1][1:0];
                                            4'd3 : lbmem[0][128 +: 4]   <= casc[0][2][3:0];
                                            4'd4 : lbmem[0][192 +: 8]   <= casc[0][3][7:0];
                                            4'd5 : lbmem[0][256 +: 16]  <= casc[0][4][15:0];
                                            4'd6 : lbmem[0][320 +: 32]  <= casc[0][5][31:0];
                                            4'd7 : lbmem[0][384 +: 64]  <= casc[0][6][63:0];
                                            4'd8 : lbmem[0][448 +: 128] <= casc[0][7][127:0];
                                            4'd9 : lbmem[0][576 +: 256] <= casc[0][8][255:0];
                                            4'd10: lbmem[0][832 +: 512] <= casc[0][9][511:0];
                                            default: ;
                                        endcase
                                    end
                                end
                                leaf_cnt <= leaf_cnt + 11'd1;
                                phase[1] <= PH_C;
                                if (stop_l != 0) begin
                                    cur_level <= stop_l;
                                end else begin
                                    state <= ST_CHK;
                                end
                            end
                        end else begin
                            phase[cur_level] <= PH_C;
                            cur_level <= cur_level - 4'd1;
                            phase[cur_level - 4'd1] <= PH_F;
                        end
                    end
                end else begin
                    chunk <= chunk + 5'd1;
                end
            end

            // -------------------------------------------------------
            ST_FORK: begin
                // one-cycle sort + copy + leaf update
                n_paths <= new_n_paths;
                for (pp = 0; pp < NB; pp = pp + 1) begin
                    if (pp < new_n_paths) begin
                        lbmem[pp] <= lb_next_fork[pp];
                        uvec[pp]  <= u_next_fork[pp];
                        crc_r[pp] <= crc8_step(crc_src_mux[pp], sel_bit[pp]);
                        pm[pp]    <= sel_pm[pp];
                        if (!fork_after_right) begin
                            // left leaf: lb bit already set in lb_next_fork
                        end
                    end
                end
                leaf_cnt <= leaf_cnt + 11'd1;
                if (!fork_after_right) begin
                    phase[1] <= PH_G;
                    cur_level <= 4'd1;
                    state <= ST_RUN;
                end else begin
                    phase[1] <= PH_C;
                    if (stop_l != 0) begin
                        cur_level <= stop_l;
                        state <= ST_RUN;
                    end else begin
                        state <= ST_CHK;
                    end
                end
            end

            // -------------------------------------------------------
            ST_CHK: begin
                if (mode_r == MODE_SCL) begin
                    bits_out <= uvec[final_sel];
                    crc_ok <= final_crcok;
                    attempts_used <= 4'd1;
                    out_valid <= 1'b1;
                    state <= ST_IDLE;
                end else if (mode_r == MODE_SCF) begin
                    if (crc_r[0] == 8'h00 || attempt >= TMAX) begin
                        bits_out <= uvec[0];
                        crc_ok <= (crc_r[0] == 8'h00);
                        attempts_used <= attempt;
                        out_valid <= 1'b1;
                        state <= ST_IDLE;
                    end else begin
                        // retry with next flip bit
                        flip_idx <= s_idx[attempt - 4'd1];
                        attempt <= attempt + 4'd1;
                        cur_level <= NL;
                        for (pp = 1; pp <= NL; pp = pp + 1) phase[pp] <= PH_F;
                        chunk <= 5'd0;
                        leaf_cnt <= 11'd0;
                        n_paths <= 3'd1;
                        for (pp = 0; pp < NB; pp = pp + 1) begin
                            lbmem[pp] <= {LBMEM{1'b0}};
                            uvec[pp] <= {1024{1'b0}};
                            crc_r[pp] <= 8'h00;
                            pm[pp] <= {PMW{1'b0}};
                        end
                        state <= ST_RUN;
                    end
                end else begin
                    // SC
                    bits_out <= uvec[0];
                    crc_ok <= 1'b1;
                    attempts_used <= 4'd1;
                    out_valid <= 1'b1;
                    state <= ST_IDLE;
                end
            end

            default: state <= ST_IDLE;
            endcase
        end
    end

endmodule
