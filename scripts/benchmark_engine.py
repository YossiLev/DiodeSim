"""Run completed roundtrip timings without starting a server or saving a run.

Example: python scripts/benchmark_engine.py --nz 1200 --nx 32 --backend c
"""
import argparse
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from diodesim.config import Configuration
from diodesim.solver import TravelingWaveSolver


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nz", type=int, default=40)
    parser.add_argument("--nx", type=int, default=32)
    parser.add_argument("--n-roundtrips", type=int, default=1)
    parser.add_argument("--backend", choices=("c", "python"), default="c")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    os.environ["DIODESIM_BACKEND"] = args.backend
    os.environ["DIODESIM_THREADS"] = str(args.threads)
    solver = TravelingWaveSolver(Configuration.from_dict({"nx": args.nx, "nz": args.nz}))
    start = last = time.perf_counter()

    def progress():
        nonlocal last
        now = time.perf_counter()
        if now-last >= 20:
            print(f"{solver.step_number}/{args.n_roundtrips*solver.config.roundtrip_steps} steps, "
                  f"{now-start:.1f} seconds", file=sys.stderr, flush=True)
            last = now

    solver.advance_roundtrips(n_roundtrips=args.n_roundtrips, progress=progress)
    elapsed = time.perf_counter()-start
    print(json.dumps({"environment": solver.environment, "nx": args.nx, "nz": args.nz,
        "threads": args.threads, "n_roundtrips": args.n_roundtrips,
        "steps": solver.step_number, "seconds": elapsed,
        "seconds_per_roundtrip": elapsed/args.n_roundtrips,
        "final_energy_au": solver.history[-1][1]}, indent=2))


if __name__ == "__main__":
    main()
