"""Deterministic nonlinear single-pass refinement check, not a mode-locking proof.

Run from the repository: .venv/bin/python scripts/check_section_convergence.py
A prescribed 10-ps pulse is a numerical test input only; production starts in noise.
"""
import json
import os
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from diodesim.config import Configuration
from diodesim.solver import TravelingWaveSolver


def single_pass(nz, substeps):
    c = Configuration.from_dict({"nz": nz, "temporal_substeps": substeps,
        "arm_mode": "delay_only", "output_fraction": 1, "noise_amplitude": 0})
    s = TravelingWaveSolver(c)
    # Tap the field after the chip rather than waiting for the external arm.
    # This intentional test-only fixture does not model a complete cavity.
    s.right.buffer = np.zeros((1, c.nx), dtype=complex)
    steps = round(140/c.dt_ps)
    t = np.arange(steps)*c.dt_ps
    pulse = np.exp(-2*np.log(2)*((t-30)/10)**2)
    lateral = np.exp(-(s.x_um/85)**2)
    shift = substeps-1  # Preserve one-way transit relative to the external input.
    s.left.buffer[shift:shift+steps] = pulse[:, None]*lateral
    s.advance(steps)
    return s.output_power[:steps].copy(), c.dt_ps


def main():
    os.environ.setdefault("DIODESIM_BACKEND", "c")
    reference = None
    rows = []
    for nz, k in [(600, 1), (300, 2), (200, 3), (120, 5), (60, 10)]:
        trace, dt = single_pass(nz, k)
        if reference is None:
            reference = trace
        rows.append({"nz": nz, "temporal_substeps": k, "dt_ps": dt,
            "relative_trace_l2_error": float(np.linalg.norm(trace-reference)/np.linalg.norm(reference)),
            "energy_au": float(trace.sum()*dt)})
    print(json.dumps({"experiment": "10 ps nonlinear single pass", "results": rows}, indent=2))


if __name__ == "__main__":
    main()
