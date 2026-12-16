`timescale 1ns/1ps
module tb_unrolled;
    logic clk = 0;
    always #5 clk = ~clk;
    logic rst_n;
    logic in_valid;
    reg [4095:0] llr_in;
    wire frame_ready;
    wire [1023:0] bits_out;
    wire [868:0] payload_out;
    wire out_valid;

    unrolled_decoder dut (
        .clk(clk), .rst_n(rst_n), .in_valid(in_valid), .llr_in(llr_in),
        .frame_ready(frame_ready), .bits_out(bits_out),
        .payload_out(payload_out), .out_valid(out_valid)
    );

    localparam integer MAXF = 16;
    reg [4095:0] llr_frames [0:MAXF-1];
    reg [1023:0] cw_exp [0:MAXF-1];
    reg [1023:0] pay_exp [0:MAXF-1];
    integer n_frames, gap_cyc;
    reg [8*256-1:0] vecfile;
    integer fd, rc, i, f, j, lv;
    reg [1023:0] tmp_cw, tmp_pay;
    integer cyc;
    integer accept_cyc [0:MAXF-1];
    integer out_cyc [0:MAXF-1];
    integer got, errors;
    integer drive_cyc, base_cyc;
    reg [1023:0] diff;
    integer first_diff;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) cyc <= 0;
        else cyc <= cyc + 1;
    end

    // monitor outputs (sample after edge)
    always @(posedge clk) begin
        #1;
        if (rst_n && out_valid) begin
            if (got >= n_frames) begin
                $display("ERROR unexpected output");
            end else begin
                diff = bits_out ^ cw_exp[got];
                if (diff !== 1024'd0) begin
                    errors = errors + 1;
                    first_diff = -1;
                    for (j = 0; j < 1024; j = j + 1)
                        if (diff[j] && first_diff < 0) first_diff = j;
                    $display("MISMATCH frame %0d codeword first_diff=%0d", got, first_diff);
                end
                if (payload_out !== pay_exp[got][868:0]) begin
                    errors = errors + 1;
                    $display("MISMATCH frame %0d payload", got);
                end
                $display("OUT valid at cyc=%0d frame %0d", cyc, got);
                out_cyc[got] = cyc;
                got = got + 1;
            end
        end
    end

    initial begin
        if (!$value$plusargs("VEC=%s", vecfile)) begin
            $display("ERROR need +VEC"); $finish;
        end
        fd = $fopen(vecfile, "r");
        if (fd == 0) begin $display("ERROR open %0s", vecfile); $finish; end
        rc = $fscanf(fd, "%d %d\n", n_frames, gap_cyc);
        for (f = 0; f < n_frames; f = f + 1) begin
            rc = $fscanf(fd, "%h\n", tmp_cw);
            rc = $fscanf(fd, "%h\n", tmp_pay);
            cw_exp[f] = tmp_cw;
            pay_exp[f] = tmp_pay;
            llr_frames[f] = 4096'd0;
            for (i = 0; i < 1024; i = i + 1) begin
                rc = $fscanf(fd, "%d\n", lv);
                llr_frames[f][i*4 +: 4] = lv[3:0];
            end
        end
        $fclose(fd);
        $display("TB loaded frames=%0d", n_frames);
        in_valid = 1'b0;
        llr_in = 4096'd0;
        rst_n = 1'b0;
        got = 0; errors = 0;
        repeat (4) @(posedge clk);
        @(negedge clk); rst_n = 1'b1;
        @(negedge clk);
        while (!frame_ready) @(negedge clk);

        base_cyc = cyc; // cyc at negedge where frame 0 is driven
        for (f = 0; f < n_frames; f = f + 1) begin
            if (f == 0) begin
                // at negedge with frame_ready high
            end else begin
                while (cyc < base_cyc + f*gap_cyc) @(negedge clk);
                if (!frame_ready) begin
                    $display("ERROR frame %0d frame_ready low at scheduled injection", f);
                    errors = errors + 1;
                end
            end
            llr_in = llr_frames[f];
            in_valid = 1'b1;
            accept_cyc[f] = cyc + 1;
            @(negedge clk);
            in_valid = 1'b0;
            llr_in = 4096'd0;
        end

        $display("TB: all frames driven at cyc=%0d got=%0d", cyc, got);
        // wait for all outputs or timeout
        i = 0;
        while (got < n_frames && i < 2000) begin
            @(negedge clk);
            i = i + 1;
        end
        if (got < n_frames) begin
            $display("ERROR timeout got=%0d/%0d", got, n_frames);
            errors = errors + 1;
        end else begin
            for (f = 0; f < n_frames; f = f + 1) begin
                $display("FRAME %0d accept_cyc=%0d out_cyc=%0d latency=%0d",
                         f, accept_cyc[f], out_cyc[f], out_cyc[f] - accept_cyc[f]);
            end
        end
        $display("RESULT frames=%0d errors=%0d", n_frames, errors);
        if (errors == 0) $display("PASS");
        else $display("FAIL");
        $finish;
    end
endmodule
