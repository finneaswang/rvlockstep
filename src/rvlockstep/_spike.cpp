// Thin pybind11 binding over upstream Spike (riscv-isa-sim) for lockstep use.
// Exposes: memory load/store, single step with per-step commit info, GPR/PC/CSR access.
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <riscv/cfg.h>
#include <riscv/disasm.h>
#include <riscv/devices.h>
#include <riscv/processor.h>
#include <riscv/sim.h>

#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace py = pybind11;

struct StepInfo {
  uint64_t pc;        // pc of the instruction that was executed
  uint32_t insn;      // raw instruction bits (as fetched from memory)
  uint64_t next_pc;   // architectural pc after the step
  bool trapped;       // true if the instruction did not retire (exception)
  uint64_t mcause;    // valid when trapped
  std::vector<std::pair<uint32_t, uint64_t>> xreg_writes;  // (rd, value), x0 excluded
  std::vector<std::pair<uint32_t, uint64_t>> csr_writes;   // (csr, value)
  std::vector<std::tuple<uint64_t, uint64_t, uint32_t>> mem_reads;   // (addr, value, size)
  std::vector<std::tuple<uint64_t, uint64_t, uint32_t>> mem_writes;  // (addr, value, size)
};

class Spike {
 public:
  Spike(const std::string &isa, const std::string &priv,
        const std::vector<std::pair<uint64_t, uint64_t>> &mem_regions, uint64_t start_pc)
      : isa_(isa), priv_(priv) {
    cfg_ = std::make_unique<cfg_t>();
    cfg_->isa = isa_.c_str();
    cfg_->priv = priv_.c_str();
    cfg_->hartids = {0};
    cfg_->start_pc.set_global(start_pc);
    std::vector<mem_cfg_t> layout;
    std::vector<std::pair<reg_t, abstract_mem_t *>> mems;
    for (auto &r : mem_regions) {
      layout.emplace_back(r.first, r.second);
      auto *m = new mem_t(r.second);
      mems_.push_back({r.first, r.second, m});
      mems.emplace_back(r.first, m);
    }
    cfg_->mem_layout = layout;
    std::vector<std::string> args = {"none"};
    sim_ = std::make_unique<sim_t>(cfg_.get(), /*halted=*/false, mems,
                                   std::vector<device_factory_sargs_t>{},
                                   /*dtb_discovery=*/false, args,
                                   std::optional<debug_module_config_t>{}, "/dev/null",
                                   /*dtb_enabled=*/false, /*dtb_file=*/nullptr,
                                   /*socket_enabled=*/false, /*cmd_file=*/nullptr,
                                   std::optional<unsigned long long>{});
    proc_ = sim_->get_core(0);
    proc_->enable_log_commits();
    proc_->get_state()->pc = start_pc;
  }

  void write_mem(uint64_t addr, py::bytes data) {
    std::string s = data;
    auto m = find(addr, s.size());
    if (!m.mem->store(addr - m.base, s.size(), reinterpret_cast<const uint8_t *>(s.data())))
      throw std::runtime_error("store failed");
  }

  py::bytes read_mem(uint64_t addr, size_t len) {
    std::string out(len, '\0');
    auto m = find(addr, len);
    if (!m.mem->load(addr - m.base, len, reinterpret_cast<uint8_t *>(out.data())))
      throw std::runtime_error("load failed");
    return py::bytes(out);
  }

  StepInfo step() {
    state_t *s = proc_->get_state();
    StepInfo r{};
    r.pc = s->pc & mask();
    r.insn = fetch32(r.pc);
    uint64_t instret = proc_->get_csr(CSR_MINSTRET);
    proc_->step(1);
    r.next_pc = s->pc & mask();
    r.trapped = proc_->get_csr(CSR_MINSTRET) == instret;
    if (r.trapped) r.mcause = proc_->get_csr(CSR_MCAUSE);
    for (auto &kv : s->log_reg_write) {
      uint64_t key = kv.first;
      uint32_t idx = key >> 4, type = key & 0xf;
      uint64_t val = kv.second.v[0] & (type == 0 ? mask() : ~0ull);
      if (type == 0) {
        if (idx != 0) r.xreg_writes.emplace_back(idx, val);
      } else if (type == 4) {
        r.csr_writes.emplace_back(idx, val);
      }
    }
    for (auto &t : s->log_mem_read)
      r.mem_reads.emplace_back(std::get<0>(t) & mask(), std::get<1>(t), std::get<2>(t));
    for (auto &t : s->log_mem_write)
      r.mem_writes.emplace_back(std::get<0>(t) & mask(), std::get<1>(t), std::get<2>(t));
    return r;
  }

  uint64_t get_pc() { return proc_->get_state()->pc & mask(); }
  void set_pc(uint64_t pc) { proc_->get_state()->pc = pc; }
  uint64_t get_xreg(unsigned i) { return proc_->get_state()->XPR[i] & mask(); }
  void set_xreg(unsigned i, uint64_t v) { proc_->get_state()->XPR.write(i, v); }
  std::vector<uint64_t> get_xregs() {
    std::vector<uint64_t> v(32);
    for (unsigned i = 0; i < 32; i++) v[i] = proc_->get_state()->XPR[i] & mask();
    return v;
  }
  uint64_t get_csr(int which) { return proc_->get_csr(which); }
  unsigned xlen() { return proc_->get_xlen(); }
  std::string disasm(uint32_t insn) {
    return proc_->get_disassembler()->disassemble(insn_t(insn));
  }

 private:
  uint64_t mask() { return proc_->get_xlen() == 32 ? 0xffffffffull : ~0ull; }
  struct Region { uint64_t base, size; mem_t *mem; };
  Region find(uint64_t addr, size_t len) {
    for (auto &r : mems_)
      if (addr >= r.base && addr + len <= r.base + r.size) return r;
    throw std::out_of_range("address not in any Spike memory region");
  }
  uint32_t fetch32(uint64_t pc) {
    for (auto &r : mems_)
      if (pc >= r.base && pc + 4 <= r.base + r.size) {
        uint32_t w = 0;
        r.mem->load(pc - r.base, 4, reinterpret_cast<uint8_t *>(&w));
        return w;
      }
    return 0;
  }
  std::string isa_, priv_;
  std::unique_ptr<cfg_t> cfg_;
  std::unique_ptr<sim_t> sim_;
  processor_t *proc_;
  std::vector<Region> mems_;
};

PYBIND11_MODULE(_spike, m) {
  m.doc() = "Minimal Spike binding for rvlockstep";
  py::class_<StepInfo>(m, "StepInfo")
      .def_readonly("pc", &StepInfo::pc)
      .def_readonly("insn", &StepInfo::insn)
      .def_readonly("next_pc", &StepInfo::next_pc)
      .def_readonly("trapped", &StepInfo::trapped)
      .def_readonly("mcause", &StepInfo::mcause)
      .def_readonly("xreg_writes", &StepInfo::xreg_writes)
      .def_readonly("csr_writes", &StepInfo::csr_writes)
      .def_readonly("mem_reads", &StepInfo::mem_reads)
      .def_readonly("mem_writes", &StepInfo::mem_writes);
  py::class_<Spike>(m, "Spike")
      .def(py::init<const std::string &, const std::string &,
                    const std::vector<std::pair<uint64_t, uint64_t>> &, uint64_t>(),
           py::arg("isa"), py::arg("priv"), py::arg("mem_regions"), py::arg("start_pc"))
      .def("write_mem", &Spike::write_mem)
      .def("read_mem", &Spike::read_mem)
      .def("step", &Spike::step)
      .def("get_pc", &Spike::get_pc)
      .def("set_pc", &Spike::set_pc)
      .def("get_xreg", &Spike::get_xreg)
      .def("set_xreg", &Spike::set_xreg)
      .def("get_xregs", &Spike::get_xregs)
      .def("get_csr", &Spike::get_csr)
      .def("xlen", &Spike::xlen)
      .def("disasm", &Spike::disasm);
}
