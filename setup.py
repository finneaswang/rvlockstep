import os
from pybind11.setup_helpers import Pybind11Extension, build_ext
from setuptools import setup

spike = os.environ.get("SPIKE_PREFIX", "/opt/spike")
ext = Pybind11Extension(
    "rvlockstep._spike",
    ["src/rvlockstep/_spike.cpp"],
    include_dirs=[f"{spike}/include",
                  f"{spike}/include/softfloat"],
    library_dirs=[f"{spike}/lib"],
    libraries=["riscv"],
    runtime_library_dirs=[f"{spike}/lib"],
    cxx_std=20,
)
setup(ext_modules=[ext], cmdclass={"build_ext": build_ext})
