"""Build the Spike binding.

Default: build the vendored Spike (third_party/riscv-isa-sim) from source and link it statically,
so `pip install .` (or the sdist) needs only a C++ compiler and make.
Set SPIKE_PREFIX=/path/to/installed/spike to link an existing install instead (faster for development).
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

from pybind11.setup_helpers import Pybind11Extension
from pybind11.setup_helpers import build_ext as _build_ext
from setuptools import setup

ROOT = Path(__file__).resolve().parent
SPIKE_SRC = ROOT / "third_party" / "riscv-isa-sim"
STATIC_LIBS = ["riscv", "disasm", "softfloat", "fesvr", "fdt"]


class build_ext(_build_ext):
    def build_extension(self, ext):
        prefix = os.environ.get("SPIKE_PREFIX")
        if prefix:
            ext.include_dirs += [f"{prefix}/include", f"{prefix}/include/softfloat"]
            ext.library_dirs += [f"{prefix}/lib"]
            ext.libraries += ["riscv"]
            ext.runtime_library_dirs += [f"{prefix}/lib"]
        else:
            bdir = Path(self.build_temp).resolve() / "spike"
            self._build_spike(bdir)
            ext.include_dirs += [str(SPIKE_SRC), str(SPIKE_SRC / "softfloat"), str(bdir)]
            libs = [str(bdir / f"lib{n}.a") for n in STATIC_LIBS]
            # Link every object: Spike registers devices/extensions from static initializers.
            if sys.platform == "darwin":
                ext.extra_link_args += [f"-Wl,-force_load,{lib}" for lib in libs]
                ext.extra_link_args += ["-Wl,-x"]  # drop local symbols
            else:
                ext.extra_link_args += ["-Wl,--whole-archive", *libs, "-Wl,--no-whole-archive",
                                        "-ldl", "-lpthread", "-s"]  # -s: drop debug info (311 MB -> 14 MB)
        super().build_extension(ext)

    def _build_spike(self, bdir: Path):
        if all((bdir / f"lib{n}.a").exists() for n in STATIC_LIBS):
            return
        bdir.mkdir(parents=True, exist_ok=True)
        if not (bdir / "Makefile").exists():
            env = dict(os.environ)
            # Spike's configure insists on finding dtc, but the binding never runs it (dtb_enabled
            # is false). Hand configure a stand-in path so the build doesn't need dtc installed.
            if "DTC" not in env and shutil.which("dtc") is None:
                env["DTC"] = shutil.which("false") or "/usr/bin/false"
            subprocess.check_call([str(SPIKE_SRC / "configure"), "--without-boost",
                                   "--without-boost-asio", "--without-boost-regex"], cwd=bdir, env=env)
        jobs = os.environ.get("RVLOCKSTEP_JOBS", str(os.cpu_count() or 2))
        subprocess.check_call(["make", f"-j{jobs}", *[f"lib{n}.a" for n in STATIC_LIBS]], cwd=bdir)


ext = Pybind11Extension("rvlockstep._spike", ["src/rvlockstep/_spike.cpp"], cxx_std=20)
setup(ext_modules=[ext], cmdclass={"build_ext": build_ext})
