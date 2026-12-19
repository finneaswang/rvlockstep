# cocotb + Verilator lockstep run for PicoRV32.
#   make PROGRAM=build/sort.elf          # normal core
#   make PROGRAM=build/sort.elf BUG=RVLS_BUG_SLTU      # core with an injected bug
#   (BUG can also be PICORV32_TESTBUG_001..005, PicoRV32's own riscv-formal bug set)
SIM ?= verilator
TOPLEVEL_LANG = verilog
TOPLEVEL = tb_top
MODULE = test_lockstep
VERILOG_SOURCES = $(PWD)/rtl/tb_top.v $(PWD)/rtl/picorv32.v
COMPILE_ARGS += -DRISCV_FORMAL -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD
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
