// Minimal Ibex harness for rvlockstep: 64 KiB RAM at 0x8000_0000, RVFI on top-level ports.
// Ibex boots at boot_addr + 0x80, so programs are linked with _start at 0x8000_0080.
module tb_ibex #(
  parameter int unsigned MemBytes = 64 * 1024,
  parameter logic [31:0] MemBase  = 32'h8000_0000
) (
  input  logic        clk,
  input  logic        rst_n,
  input  logic        irq_timer,   // machine timer interrupt line, driven by the test
  output logic        rvfi_valid,
  output logic [63:0] rvfi_order,
  output logic [31:0] rvfi_insn,
  output logic        rvfi_trap,
  output logic        rvfi_halt,
  output logic        rvfi_intr,
  output logic [ 4:0] rvfi_rd_addr,
  output logic [31:0] rvfi_rd_wdata,
  output logic [31:0] rvfi_pc_rdata,
  output logic [31:0] rvfi_pc_wdata,
  output logic [31:0] rvfi_mem_addr,
  output logic [ 3:0] rvfi_mem_rmask,
  output logic [ 3:0] rvfi_mem_wmask,
  output logic [31:0] rvfi_mem_rdata,
  output logic [31:0] rvfi_mem_wdata
);
  localparam int Words = MemBytes / 4;
  logic [31:0] mem [Words];

  initial begin
    string hex;
    if ($value$plusargs("hex=%s", hex)) $readmemh(hex, mem);
  end

  // Instruction port: grant immediately, data one cycle later.
  logic        instr_req, instr_rvalid;
  logic [31:0] instr_addr, instr_rdata;
  // Data port
  logic        data_req, data_we, data_rvalid;
  logic [ 3:0] data_be;
  logic [31:0] data_addr, data_wdata, data_rdata;

  function automatic int unsigned widx(logic [31:0] a);
    return int'((a - MemBase) >> 2) % Words;
  endfunction

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      instr_rvalid <= 1'b0;
      data_rvalid  <= 1'b0;
    end else begin
      instr_rvalid <= instr_req;
      if (instr_req) instr_rdata <= mem[widx(instr_addr)];
      data_rvalid <= data_req;
      if (data_req) begin
        if (data_we) begin
          for (int b = 0; b < 4; b++)
            if (data_be[b]) mem[widx(data_addr)][8*b +: 8] <= data_wdata[8*b +: 8];
        end else begin
          data_rdata <= mem[widx(data_addr)];
        end
      end
    end
  end

  ibex_top #(
    .RV32M  (ibex_pkg::RV32MFast),
    .RV32B  (ibex_pkg::RV32BNone),
    .RV32ZC (ibex_pkg::RV32ZcaZcb)
  ) u_ibex (
    .clk_i                    (clk),
    .rst_ni                   (rst_n),
    .test_en_i                (1'b0),
    .scan_rst_ni              (1'b1),
    .ram_cfg_icache_tag_i     ('{default: prim_ram_1p_pkg::RAM_1P_CFG_REQ_DEFAULT}),
    .ram_cfg_icache_tag_o     (),
    .ram_cfg_icache_data_i    ('{default: prim_ram_1p_pkg::RAM_1P_CFG_REQ_DEFAULT}),
    .ram_cfg_icache_data_o    (),
    .cheriot_enable_i         (ibex_pkg::IbexMuBiOff),
    .cheriot_enable_shadow_i  (ibex_pkg::IbexMuBiOff),
    .cheriot_enable_cmp_i     (ibex_pkg::IbexMuBiOff),
    .hart_id_i                (32'b0),
    .boot_addr_i              (MemBase),
    .trvk_heap_base_addr_i    (32'h0),
    .instr_req_o              (instr_req),
    .instr_gnt_i              (instr_req),
    .instr_rvalid_i           (instr_rvalid),
    .instr_addr_o             (instr_addr),
    .instr_rdata_i            (instr_rdata),
    .instr_rdata_intg_i       ('0),
    .instr_err_i              (1'b0),
    .data_req_o               (data_req),
    .data_gnt_i               (data_req),
    .data_rvalid_i            (data_rvalid),
    .data_we_o                (data_we),
    .data_be_o                (data_be),
    .data_addr_o              (data_addr),
    .data_wdata_o             (data_wdata),
    .data_wdata_intg_o        (),
    .data_tag_o               (),
    .data_rdata_i             (data_rdata),
    .data_rdata_intg_i        ('0),
    .data_tag_i               (ibex_pkg::IbexMuBiOff),
    .data_err_i               (1'b0),
    .trvk_revbm_req_o         (),
    .trvk_revbm_gnt_i         (1'b0),
    .trvk_revbm_rvalid_i      (1'b0),
    .trvk_revbm_addr_o        (),
    .trvk_revbm_rdata_i       ('0),
    .trvk_revbm_rdata_intg_i  ('0),
    .trvk_revbm_err_i         (1'b0),
    .irq_software_i           (1'b0),
    .irq_timer_i              (irq_timer),
    .irq_external_i           (1'b0),
    .irq_fast_i               (15'b0),
    .irq_nm_i                 (1'b0),
    .scramble_key_valid_i     ('0),
    .scramble_key_i           ('0),
    .scramble_nonce_i         ('0),
    .scramble_req_o           (),
    .debug_req_i              (1'b0),
    .crash_dump_o             (),
    .double_fault_seen_o      (),
    .rvfi_valid, .rvfi_order, .rvfi_insn, .rvfi_trap, .rvfi_halt, .rvfi_intr,
    .rvfi_mode (), .rvfi_ixl (),
    .rvfi_rs1_addr (), .rvfi_rs2_addr (), .rvfi_rs3_addr (),
    .rvfi_rs1_rdata (), .rvfi_rs2_rdata (), .rvfi_rs3_rdata (),
    .rvfi_rs1_rcap (), .rvfi_rs2_rcap (), .rvfi_rd_wcap (),
    .rvfi_rd_addr, .rvfi_rd_wdata, .rvfi_pc_rdata, .rvfi_pc_wdata,
    .rvfi_mem_addr, .rvfi_mem_rmask, .rvfi_mem_wmask, .rvfi_mem_rdata, .rvfi_mem_wdata,
    .rvfi_mem_is_cap (), .rvfi_mem_rcap (), .rvfi_mem_wcap (),
    .rvfi_ext_pre_mip (), .rvfi_ext_post_mip (), .rvfi_ext_nmi (), .rvfi_ext_nmi_int (),
    .rvfi_ext_debug_req (), .rvfi_ext_debug_mode (), .rvfi_ext_rf_wr_suppress (),
    .rvfi_ext_mcycle (), .rvfi_ext_mhpmcounters (), .rvfi_ext_mhpmcountersh (),
    .rvfi_ext_ic_scr_key_valid (), .rvfi_ext_irq_valid (),
    .rvfi_ext_expanded_insn_valid (), .rvfi_ext_expanded_insn (), .rvfi_ext_expanded_insn_last (),
    .fetch_enable_i           (ibex_pkg::IbexMuBiOn),
    .mcounteren_writable_i    (ibex_pkg::IbexMuBiOn),
    .alert_minor_o            (),
    .alert_major_internal_o   (),
    .alert_major_bus_o        (),
    .core_sleep_o             (),
    .lockstep_cmp_en_o        (),
    .data_req_shadow_o        (),
    .data_we_shadow_o         (),
    .data_be_shadow_o         (),
    .data_addr_shadow_o       (),
    .data_wdata_shadow_o      (),
    .data_wdata_intg_shadow_o (),
    .instr_req_shadow_o       (),
    .instr_addr_shadow_o      (),
    .trvk_revbm_req_shadow_o  (),
    .trvk_revbm_addr_shadow_o ()
  );
endmodule
