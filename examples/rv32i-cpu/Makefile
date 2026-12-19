# cocotb + Verilator lockstep run for the rv32i-cpu pipeline (RTL not vendored).
#   make RV32I_CPU_ROOT=~/rv32i-cpu PROGRAM=build/sort.elf
#   make ... WIDTH=2            # dual issue: two RVFI channels per cycle (NRET=2)
#   make ... EXT_C=1 PROGRAM=build/randc1.elf
#   make ... PREDICTOR=bht CACHE_BYTES=1024   # other core configurations
#   SIM_TAG names the build directory, e.g. when RV32I_CPU_ROOT points at a mutated copy
SIM ?= verilator
TOPLEVEL_LANG = verilog
TOPLEVEL = tb_rv32i_cpu
MODULE = test_lockstep
ifeq ($(RV32I_CPU_ROOT),)
$(error set RV32I_CPU_ROOT to a checkout of the rv32i-cpu repository)
endif
WIDTH ?= 1
EXT_C ?= 0
PREDICTOR ?= btfn
CACHE_BYTES ?= 0
RTL := $(abspath $(RV32I_CPU_ROOT))/rtl
VERILOG_SOURCES = $(RTL)/rv32i_pkg.sv $(sort $(filter-out $(RTL)/rv32i_pkg.sv,$(wildcard $(RTL)/*.sv))) \
                  $(PWD)/rtl/tb_rv32i_cpu.sv
COMPILE_ARGS += -DRV32I_RVFI -GWIDTH=$(WIDTH) -GEXT_C=$(EXT_C) -GPREDICTOR='"$(PREDICTOR)"' -GCACHE_BYTES=$(CACHE_BYTES) -Wno-fatal -Wno-lint -Wno-style -Wno-PINMISSING
SIM_BUILD = sim_build_w$(WIDTH)_c$(EXT_C)_$(PREDICTOR)_k$(CACHE_BYTES)$(if $(SIM_TAG),_$(SIM_TAG))
PROGRAM ?= build/basic.elf
export PROGRAM := $(abspath $(PROGRAM))
export RVLS_NRET := $(WIDTH)
export RVLS_ISA := $(if $(filter 1,$(EXT_C)),rv32imc_zicsr,rv32im_zicsr)
PLUSARGS += +IMEM=$(basename $(PROGRAM)).hex +DMEM=$(basename $(PROGRAM)).hex
export PYTHONPATH := $(abspath ../common)$(if $(PYTHONPATH),:$(PYTHONPATH))
include $(shell cocotb-config --makefiles)/Makefile.sim
