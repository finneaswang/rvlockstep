// cocotb harness for the rv32i-cpu five-stage pipeline (github.com/finneaswang/rv32i-cpu,
// not vendored here: point RV32I_CPU_ROOT at a checkout). The core already has an RVFI
// port behind `RV32I_RVFI`; this wrapper only lifts it to the top level.
// Memory: the core's own byte-wide IMEM/DMEM (64 KiB at 0), loaded with +IMEM= / +DMEM=.
module tb_rv32i_cpu #(
  parameter int unsigned WIDTH = 1,        // ISSUE_WIDTH: 1 or 2 (dual issue -> NRET=2)
  parameter bit          EXT_C = 0,
  parameter string       PREDICTOR = "btfn",
  parameter int unsigned CACHE_BYTES = 0       // L1 I/D cache size, 0 = none
) (
  input  logic                clk,
  input  logic                reset,
  output logic                fault,
  output logic [WIDTH-1:0]    rvfi_valid,
  output logic [WIDTH-1:0]    rvfi_trap,
  output logic [WIDTH-1:0]    rvfi_halt,
  output logic [WIDTH-1:0]    rvfi_intr,
  output logic [64*WIDTH-1:0] rvfi_order,
  output logic [32*WIDTH-1:0] rvfi_insn,
  output logic [32*WIDTH-1:0] rvfi_pc_rdata,
  output logic [32*WIDTH-1:0] rvfi_pc_wdata,
  output logic [5*WIDTH-1:0]  rvfi_rd_addr,
  output logic [32*WIDTH-1:0] rvfi_rd_wdata,
  output logic [32*WIDTH-1:0] rvfi_mem_addr,
  output logic [4*WIDTH-1:0]  rvfi_mem_rmask,
  output logic [4*WIDTH-1:0]  rvfi_mem_wmask,
  output logic [32*WIDTH-1:0] rvfi_mem_rdata,
  output logic [32*WIDTH-1:0] rvfi_mem_wdata
);
  pipeline #(
    .ISSUE_WIDTH(WIDTH), .MACHINE_MODE(1), .EXT_C(EXT_C), .PREDICTOR(PREDICTOR),
    .CACHE_BYTES(CACHE_BYTES), .RAM_BASE(32'h0), .MEM_BYTES(65536)
  ) u_core (
    .clk, .reset, .fault,
    .tohost_valid(), .tohost_value(),
    .retire_valid(), .retire_pc(), .retire_instruction(), .retire_reg_write(), .retire_rd(),
    .retire_value(), .retire_mem_write(), .retire_mem_address(), .retire_mem_data(),
    .cycles(), .instret(), .branches(), .mispredicts(),
    .icache_hits(), .icache_misses(), .dcache_hits(), .dcache_misses(),
    .rvfi_valid, .rvfi_trap, .rvfi_halt, .rvfi_intr, .rvfi_order, .rvfi_insn,
    .rvfi_pc_rdata, .rvfi_pc_wdata, .rvfi_mode(), .rvfi_ixl(),
    .rvfi_rs1_addr(), .rvfi_rs2_addr(), .rvfi_rd_addr,
    .rvfi_rs1_rdata(), .rvfi_rs2_rdata(), .rvfi_rd_wdata,
    .rvfi_mem_addr, .rvfi_mem_rdata, .rvfi_mem_wdata, .rvfi_mem_rmask, .rvfi_mem_wmask,
    .retire_second_valid(), .retire_second_reg_write(), .retire_second_rd(),
    .retire_second_pc(), .retire_second_instruction(), .retire_second_value()
  );
endmodule
