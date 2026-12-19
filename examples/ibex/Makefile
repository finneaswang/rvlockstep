# cocotb + Verilator lockstep run for lowRISC Ibex (RV32IMC, vendored RTL in vendor/).
#   make PROGRAM=build/sort_imc.elf
#   make PROGRAM=build/rand3.elf BUG=RVLS_BUG_IBEX_SRA     # core with an injected bug
SIM ?= verilator
TOPLEVEL_LANG = verilog
TOPLEVEL = tb_ibex
MODULE = test_lockstep
V := $(PWD)/vendor
VERILOG_SOURCES = $(addprefix $(V)/,$(shell grep -v '^\s*$$' $(PWD)/ibex_files.f)) $(PWD)/rtl/tb_ibex.sv
COMPILE_ARGS += $(addprefix +incdir+$(V)/,$(shell cat $(PWD)/ibex_incdirs.f))
COMPILE_ARGS += -DRVFI -DDISABLE_PRIM_CDC_RAND_DELAY -Wno-fatal -Wno-lint -Wno-style --unroll-count 72
ifneq ($(BUG),)
COMPILE_ARGS += -D$(BUG)
SIM_BUILD = sim_build_$(BUG)
else
SIM_BUILD = sim_build
endif
PROGRAM ?= build/basic.elf
export PROGRAM := $(abspath $(PROGRAM))
PLUSARGS += +hex=$(basename $(PROGRAM)).hex
export PYTHONPATH := $(abspath ../common)$(if $(PYTHONPATH),:$(PYTHONPATH))
include $(shell cocotb-config --makefiles)/Makefile.sim
