`timescale 1ns/1ps
module tb_flex;
    logic clk = 0;
    always #5 clk = ~clk;
    logic rst_n;
    logic [1:0] mode;
    logic [1023:0] frozen_mask;
    logic llr_valid;
    logic signed [5:0] llr_in;
    wire frame_ready;
    wire [1023:0] bits_out;
    wire out_valid;
    wire crc_ok;
    wire [3:0] attempts_used;

    flex_decoder dut (
        .clk(clk), .rst_n(rst_n), .mode(mode), .frozen_mask(frozen_mask),
        .llr_valid(llr_valid), .llr_in(llr_in), .frame_ready(frame_ready),
        .bits_out(bits_out), .out_valid(out_valid), .crc_ok(crc_ok),
        .attempts_used(attempts_used)
    );

    integer llr [0:1023];
    reg [1023:0] mask_exp, bits_exp;
    integer mode_exp, crc_exp, attempt_exp;
    reg [8*256-1:0] vecfile;
    integer fd, rc, i, cyc, errors, first_diff;
    reg [1023:0] diff;

    initial begin
        if (!$value$plusargs("VEC=%s", vecfile)) begin
            $display("ERROR: need +VEC=<file>");
            $fatal(1);
        end
        fd = $fopen(vecfile, "r");
        if (fd == 0) begin $display("ERROR: cannot open %0s", vecfile); $fatal(1); end
        rc = $fscanf(fd, "%d %d %d\n", mode_exp, crc_exp, attempt_exp);
        rc = $fscanf(fd, "%h\n", mask_exp);
        rc = $fscanf(fd, "%h\n", bits_exp);
        for (i = 0; i < 1024; i = i + 1) begin
            rc = $fscanf(fd, "%d\n", llr[i]);
        end
        $fclose(fd);
        mode = mode_exp[1:0];
        frozen_mask = mask_exp;
        llr_valid = 1'b0;
        llr_in = 6'sd0;
        rst_n = 1'b0;
        repeat (4) @(posedge clk);
        @(negedge clk);
        rst_n = 1'b1;
        @(negedge clk);
        while (!frame_ready) @(negedge clk);
        for (i = 0; i < 1024; i = i + 1) begin
            llr_in = llr[i];
            llr_valid = 1'b1;
            @(negedge clk);
        end
        llr_valid = 1'b0;
        cyc = 0;
        while (!out_valid) begin
            @(posedge clk);
            #1;
            cyc = cyc + 1;
            if (cyc > 40000) begin
                $display("TIMEOUT waiting out_valid");
                $finish;
            end
        end
        errors = 0;
        diff = bits_out ^ bits_exp;
        first_diff = -1;
        for (i = 0; i < 1024; i = i + 1)
            if (diff[i] && first_diff < 0) first_diff = i;
        if (bits_out !== bits_exp) begin
            errors = errors + 1;
            $display("MISMATCH bits_out first_diff=%0d", first_diff);
        end
        if (crc_ok !== crc_exp[0]) begin
            errors = errors + 1;
            $display("MISMATCH crc_ok got=%0d exp=%0d", crc_ok, crc_exp);
        end
        if (attempts_used !== attempt_exp[3:0]) begin
            errors = errors + 1;
            $display("MISMATCH attempts got=%0d exp=%0d", attempts_used, attempt_exp);
        end
        $display("RESULT mode=%0d cyc=%0d crc_ok=%0d attempts=%0d errors=%0d",
                 mode_exp, cyc, crc_ok, attempts_used, errors);
        if (errors == 0) $display("PASS");
        else $display("FAIL");
        $finish;
    end
endmodule
