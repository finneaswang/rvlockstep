// Minimal PicoRV32 harness: 64 KiB RAM at 0x8000_0000, RVFI exposed for rvlockstep.
`timescale 1ns/1ps
module tb_top (
    input clk,
    input resetn,
    output trap,
    // RVFI (NRET = 1, XLEN = 32)
    output        rvfi_valid,
    output [63:0] rvfi_order,
    output [31:0] rvfi_insn,
    output        rvfi_trap,
    output        rvfi_halt,
    output        rvfi_intr,
    output [ 4:0] rvfi_rd_addr,
    output [31:0] rvfi_rd_wdata,
    output [31:0] rvfi_pc_rdata,
    output [31:0] rvfi_pc_wdata,
    output [31:0] rvfi_mem_addr,
    output [ 3:0] rvfi_mem_rmask,
    output [ 3:0] rvfi_mem_wmask,
    output [31:0] rvfi_mem_rdata,
    output [31:0] rvfi_mem_wdata
);
  localparam MEM_WORDS = 16384;
  reg [31:0] memory [0:MEM_WORDS-1];
  reg [1023:0] hexfile;
  initial begin
    if ($value$plusargs("hex=%s", hexfile)) $readmemh(hexfile, memory);
  end

  wire        mem_valid, mem_instr;
  reg         mem_ready;
  wire [31:0] mem_addr, mem_wdata;
  wire [ 3:0] mem_wstrb;
  reg  [31:0] mem_rdata;
  wire [13:0] widx = mem_addr[15:2];
  wire in_ram = mem_addr[31:16] == 16'h8000;

  always @(posedge clk) begin
    mem_ready <= 0;
    if (mem_valid && !mem_ready) begin
      mem_ready <= 1;
      mem_rdata <= in_ram ? memory[widx] : 32'h0;
      if (in_ram) begin
        if (mem_wstrb[0]) memory[widx][ 7: 0] <= mem_wdata[ 7: 0];
        if (mem_wstrb[1]) memory[widx][15: 8] <= mem_wdata[15: 8];
        if (mem_wstrb[2]) memory[widx][23:16] <= mem_wdata[23:16];
        if (mem_wstrb[3]) memory[widx][31:24] <= mem_wdata[31:24];
      end
    end
  end

  /* verilator lint_off PINMISSING */
  picorv32 #(
      .PROGADDR_RESET(32'h8000_0000),
      .PROGADDR_IRQ(32'h8000_0010),
      .ENABLE_COUNTERS(0),
      .REGS_INIT_ZERO(1),
      .CATCH_MISALIGN(1),
      .CATCH_ILLINSN(1)
  ) cpu (
      .clk(clk), .resetn(resetn), .trap(trap),
      .mem_valid(mem_valid), .mem_instr(mem_instr), .mem_ready(mem_ready),
      .mem_addr(mem_addr), .mem_wdata(mem_wdata), .mem_wstrb(mem_wstrb), .mem_rdata(mem_rdata),
      .rvfi_valid(rvfi_valid), .rvfi_order(rvfi_order), .rvfi_insn(rvfi_insn),
      .rvfi_trap(rvfi_trap), .rvfi_halt(rvfi_halt), .rvfi_intr(rvfi_intr),
      .rvfi_rd_addr(rvfi_rd_addr), .rvfi_rd_wdata(rvfi_rd_wdata),
      .rvfi_pc_rdata(rvfi_pc_rdata), .rvfi_pc_wdata(rvfi_pc_wdata),
      .rvfi_mem_addr(rvfi_mem_addr), .rvfi_mem_rmask(rvfi_mem_rmask),
      .rvfi_mem_wmask(rvfi_mem_wmask), .rvfi_mem_rdata(rvfi_mem_rdata),
      .rvfi_mem_wdata(rvfi_mem_wdata)
  );
  /* verilator lint_on PINMISSING */
endmodule
