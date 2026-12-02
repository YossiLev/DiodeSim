"""Build the optional Linux C/FFTW engine: python -m diodesim.build_native."""
import os
from pathlib import Path
import subprocess
import sys

import numpy as np


def main():
    source = Path(__file__).with_name("native") / "engine.c"
    target = source.with_name("engine.so")
    temporary = target.with_suffix(".tmp.so")
    command = [os.environ.get("CC", "cc"), "-O3", "-fno-math-errno", "-fopenmp", "-std=c11", "-fPIC", "-shared",
               str(source), "-o", str(temporary), "-I", np.get_include(), f'-DDIODESIM_NUMPY_VERSION="{np.__version__}"',
               str(Path(np.__file__).parent / "random/lib/libnpyrandom.a"),
               "-Wl,-l:libfftw3.so.3", "-lm"]
    try:
        subprocess.run(command, check=True)
        temporary.replace(target)
    except (OSError, subprocess.CalledProcessError):
        temporary.unlink(missing_ok=True)
        print("Build requires a C compiler and the FFTW3 double-precision runtime library.", file=sys.stderr)
        raise SystemExit(1)
    print(f"Built {target}. Restart the server to use the C engine.")


if __name__ == "__main__":
    main()
