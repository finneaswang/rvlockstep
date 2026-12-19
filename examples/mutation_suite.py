#!/usr/bin/env python3
"""Fixed mutation suite: every named mutant must be caught by lockstep on some program.

For each core: run the clean core on every program (all must pass), then each mutant on the
programs in order until one diverges. Prints a table and the kill rate, writes JSON/Markdown,
and exits non-zero if the clean core fails or any mutant survives.

  python3 examples/mutation_suite.py picorv32 ibex          # the public cores (CI)
  RV32I_CPU_ROOT=~/rv32i-cpu python3 examples/mutation_suite.py rv32i-cpu

Needs verilator, riscv64-unknown-elf-gcc and rvlockstep installed. Programs are built first.
For rv32i-cpu the mutants are the core's own bug set (scripts/inject_bug.py in that repo),
copied to a temporary directory; the checkout itself is not modified.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent


@dataclass
class Prog:
    name: str
    env: dict = field(default_factory=dict)


TRAPS = Prog("traps", {"RVLS_STOP": "_pass"})
IBEX_IRQ = Prog("irq_timer", {"RVLS_STOP": "_pass", "RVLS_IRQ_BITS": "0x80",
                              "RVLS_IRQ_AT": "200,537,901,1290"})
CLINT_IRQ = Prog("irq_clint", {"RVLS_STOP": "_pass", "RVLS_IRQ_BITS": "0x80",
                               "RVLS_MMIO": "0x2000000:0x10000"})


def progs(*names):
    return [Prog(n) for n in names]


# core -> (example dir, clean programs, [(mutant name, make variables, programs to try)])
SUITE = {
    "picorv32": ("picorv32",
                 progs("basic", "sort", "rand1", "rand2", "rand3") + [Prog("trap_halt"), Prog("misaligned")],
                 [("RVLS_BUG_SLTU", {"BUG": "RVLS_BUG_SLTU"}, progs("basic", "sort", "rand1"))] +
                 [(f"PICORV32_TESTBUG_00{i}", {"BUG": f"PICORV32_TESTBUG_00{i}"}, progs("basic"))
                  for i in range(1, 6)]),
    "ibex": ("ibex",
             progs("basic", "sort", "sort_imc", "muldiv", "rand1", "rand2", "randc1", "randc2") + [TRAPS, IBEX_IRQ],
             [("RVLS_BUG_IBEX_SRA", {"BUG": "RVLS_BUG_IBEX_SRA"}, progs("basic", "sort", "rand1")),
              ("RVLS_BUG_IBEX_CLWSP", {"BUG": "RVLS_BUG_IBEX_CLWSP"}, progs("sort_imc", "randc1")),
              ("RVLS_BUG_IBEX_DIVZERO", {"BUG": "RVLS_BUG_IBEX_DIVZERO"}, progs("muldiv", "randc1")),
              ("RVLS_BUG_IBEX_ECALL", {"BUG": "RVLS_BUG_IBEX_ECALL"}, [TRAPS]),
              ("RVLS_BUG_IBEX_IRQCAUSE", {"BUG": "RVLS_BUG_IBEX_IRQCAUSE"}, [IBEX_IRQ])]),
}


# Mutants a retirement-level checker cannot see: they change timing, not architectural results.
NOT_VISIBLE = {
    "rv32i-cpu bug 9": "branch target buffer stores a wrong target; mispredictions are corrected, "
                       "so every retired instruction is still right (timing-only)",
}


def rv32i_cpu_suite():
    """The rv32i-cpu repo's own injected bugs, each built with the configuration it needs."""
    root = Path(os.environ["RV32I_CPU_ROOT"]).expanduser().resolve()
    src = (root / "scripts/inject_bug.py").read_text()
    ids = sorted(int(i) for i in re.findall(r"^\s+(\d+): \(", src, re.M))
    predictor = {int(k): v for k, v in re.findall(r"(\d+): \"(\w+)\"", src.split("PREDICTOR_BY_BUG")[1].split("\n")[0])}
    general = progs("basic", "sort", "muldiv", "rand1", "rand2", "rand3", "randm1", "randm2",
                    "memstress") + [TRAPS, CLINT_IRQ]
    mutants = []
    for i in ids:
        var = {"MUTANT_ID": str(i), "PREDICTOR": predictor.get(i, "btfn")}
        if i == 17:  # direct_cache dirty-eviction bug: only exists with caches
            var["CACHE_BYTES"] = "1024"
        mutants.append((f"rv32i-cpu bug {i}", var, general))
    return ("rv32i-cpu", general, mutants)


def run_one(example: str, prog: Prog, make_vars: dict, out: Path) -> dict:
    d = HERE / example
    result = out / f"{example}-{make_vars.get('BUG', make_vars.get('MUTANT_ID', 'clean'))}-{prog.name}.json"
    env = dict(os.environ, **prog.env, RESULT_JSON=str(result))
    args = ["make", "-C", str(d), f"PROGRAM=build/{prog.name}.elf"]
    args += [f"{k}={v}" for k, v in make_vars.items() if k != "MUTANT_ID"]
    if result.exists():
        result.unlink()
    log = out / (result.stem + ".log")
    t0 = time.perf_counter()
    with log.open("w") as f:
        subprocess.run(args, env=env, stdout=f, stderr=subprocess.STDOUT)
    if not result.exists():
        return {"status": "error", "detail": f"no result, see {log}", "wall": time.perf_counter() - t0}
    r = json.loads(result.read_text())
    m = re.search(r"retirement #(\d+)", r["detail"])
    r["at"] = int(m.group(1)) if m else None
    r["first_line"] = r["detail"].splitlines()[0] if r["detail"] else ""
    return r


def build_programs(example: str) -> None:
    subprocess.run(["sh", str(HERE / example / "programs/build.sh")], check=True,
                   stdout=subprocess.DEVNULL)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cores", nargs="+", choices=[*SUITE, "rv32i-cpu"])
    ap.add_argument("--out", type=Path, default=Path("mutation-results"))
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    rows, ok = [], True
    tmp = tempfile.TemporaryDirectory(prefix="rvls-mutants-")
    for core in args.cores:
        example, clean_progs, mutants = rv32i_cpu_suite() if core == "rv32i-cpu" else SUITE[core]
        build_programs(example)
        base_vars = {}
        if core == "rv32i-cpu":
            base_vars["RV32I_CPU_ROOT"] = os.environ["RV32I_CPU_ROOT"]
        for p in clean_progs:
            r = run_one(example, p, base_vars, args.out)
            print(f"{core:10} clean       {p.name:10} {r['status']}", flush=True)
            if r["status"] != "pass":
                ok = False
                print("   ", r.get("first_line") or r["detail"])
        for name, var, tries in mutants:
            var = {**base_vars, **var}
            if "MUTANT_ID" in var:  # copy the rv32i-cpu RTL with this bug injected
                root = Path(var["RV32I_CPU_ROOT"]).expanduser()
                dest = Path(tmp.name) / f"bug-{var['MUTANT_ID']}"
                subprocess.run([sys.executable, str(root / "scripts/inject_bug.py"), "--id", var["MUTANT_ID"],
                                "--output", str(dest / "rtl")], check=True, stdout=subprocess.DEVNULL)
                var["RV32I_CPU_ROOT"] = str(dest)
                var["SIM_TAG"] = f"bug{var['MUTANT_ID']}"
            killed = None
            for p in tries:
                r = run_one(example, p, var, args.out)
                if r["status"] == "mismatch":
                    killed = (p.name, r["at"], r["first_line"])
                    break
                if r["status"] == "error":
                    killed = None
                    print(f"{core:10} {name:24} {p.name:10} ERROR {r['detail']}", flush=True)
            expected = NOT_VISIBLE.get(name)
            rows.append({"core": core, "mutant": name, "killed": bool(killed), "not_visible": expected,
                         "program": killed[0] if killed else None,
                         "retirement": killed[1] if killed else None,
                         "report": killed[2] if killed else None})
            print(f"{core:10} {name:24} " + (f"KILLED by {killed[0]} at #{killed[1]}" if killed else
                  "SURVIVED" + (f" (expected: {expected})" if expected else "")), flush=True)
            ok &= bool(killed) or bool(expected)
    killed = sum(r["killed"] for r in rows)
    visible = [r for r in rows if not r["not_visible"]]
    vkilled = sum(r["killed"] for r in visible)
    print(f"\nkill rate: {killed}/{len(rows)}" + (f"; architecturally visible mutants: {vkilled}/{len(visible)}"
                                                if len(visible) != len(rows) else ""))
    (args.out / "mutation-results.json").write_text(json.dumps(rows, indent=1))
    md = ["| core | mutant | result | first program to catch it | at retirement |", "|---|---|---|---|---|"]
    md += [f"| {r['core']} | {r['mutant']} | "
           f"{'killed' if r['killed'] else 'survived (not visible: ' + r['not_visible'] + ')' if r['not_visible'] else '**survived**'} | "
           f"{r['program'] or ''} | {r['retirement'] if r['retirement'] is not None else ''} |" for r in rows]
    md.append(f"\nKill rate: {killed}/{len(rows)}" + (f"; architecturally visible: {vkilled}/{len(visible)}"
                                                    if len(visible) != len(rows) else ""))
    (args.out / "mutation-results.md").write_text("\n".join(md) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
