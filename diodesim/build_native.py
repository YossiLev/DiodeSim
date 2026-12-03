"""Build the optional C/FFTW engine: python -m diodesim.build_native."""
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np


def platform_flags():
    if sys.platform == "linux":
        return ["-fopenmp", "-shared"], ["-Wl,-l:libfftw3.so.3", "-lm"]
    if sys.platform == "darwin":
        try:
            prefix = Path(subprocess.check_output(["brew", "--prefix"], text=True).strip())
        except (OSError, subprocess.CalledProcessError) as exc:
            raise RuntimeError("Install Homebrew and run: brew install fftw libomp") from exc
        fftw_lib = prefix / "opt/fftw/lib"
        omp = prefix / "opt/libomp"
        omp_lib = omp / "lib"
        if not all(path.is_file() for path in (
            fftw_lib / "libfftw3.dylib", omp_lib / "libomp.dylib", omp / "include/omp.h",
        )):
            raise RuntimeError("Install the native dependencies: brew install fftw libomp")
        return ["-arch", platform.machine(), "-dynamiclib", "-Xpreprocessor", "-fopenmp",
                "-I", str(omp / "include")], [
            "-Wl,-install_name,@rpath/engine.so",
            f"-L{fftw_lib}", f"-L{omp_lib}", f"-Wl,-rpath,{fftw_lib}",
            f"-Wl,-rpath,{omp_lib}", "-lfftw3", "-lomp",
        ]
    raise RuntimeError("The C engine build supports Linux and macOS.")


def main():
    source = Path(__file__).with_name("native") / "engine.c"
    target = source.with_name("engine.so")
    try:
        compile_flags, link_flags = platform_flags()
        numpy_random = Path(np.__file__).parent / "random/lib/libnpyrandom.a"
        if not numpy_random.is_file():
            raise RuntimeError(f"The active NumPy installation is missing {numpy_random}.")
        with TemporaryDirectory(prefix=".engine-build-", dir=target.parent) as directory:
            temporary = Path(directory) / target.name
            command = [os.environ.get("CC", "cc"), "-O3", "-fno-math-errno", "-std=c11", "-fPIC",
                       *compile_flags, "-I", np.get_include(), f'-DDIODESIM_NUMPY_VERSION="{np.__version__}"',
                       str(source), str(numpy_random), *link_flags, "-o", str(temporary)]
            subprocess.run(command, check=True)
            temporary.replace(target)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Could not build the C engine. {exc}", file=sys.stderr)
        raise SystemExit(1) from None
    print(f"Built {target}. Restart the server to use the C engine.")


if __name__ == "__main__":
    main()
