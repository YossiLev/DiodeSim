"""Bounded-memory snapshots of strong, separated moments inside the diode."""
import math

import numpy as np

from . import nearfield
from .config import C_MM_PS, capture_bins

CORE_ARRAYS = ("capture_scores", "capture_steps", "capture_maps", "capture_completed_maps")
FIELD_ARRAYS = ("capture_fields", "capture_completed_fields")
ARRAYS = (*CORE_ARRAYS, *FIELD_ARRAYS)
SEPARATION_PS = 100 / C_MM_PS  # 10 cm of propagation in vacuum, not in the chip.


def initialize(solver):
    c = solver.config
    bins = capture_bins(c.roundtrip_steps, c.dt_ps)
    solver.capture_scores = np.full(bins, -1.0)
    solver.capture_steps = np.full(bins, -1, dtype=np.int64)
    solver.capture_maps = np.zeros((bins, 3, c.nz, c.nx))
    solver.capture_completed_maps = np.zeros((3, 3, c.nz, c.nx))
    solver.capture_fields = np.zeros((bins, 2, c.nz, c.nx), dtype=np.complex64)
    solver.capture_completed_fields = np.zeros((3, 2, c.nz, c.nx), dtype=np.complex64)
    solver.capture_phase_start_step = 0
    solver.capture_phase_roundtrip = 0
    solver.capture_events = []
    solver.capture_roundtrip = 0
    solver.capture_start_step = 0


def sample(solver):
    """Python reference: capture the updated fields at step_number+1."""
    n = solver.config.roundtrip_steps
    if solver.step_number % n == 0:
        solver.capture_scores.fill(-1)
        solver.capture_steps.fill(-1)
    plus, minus = np.abs(solver.plus)**2, np.abs(solver.minus)**2
    total = float((plus+minus).sum())
    slot = (solver.step_number % n)*len(solver.capture_scores)//n
    if total > solver.capture_scores[slot]:
        solver.capture_scores[slot] = total
        solver.capture_steps[slot] = solver.step_number+1
        solver.capture_maps[slot] = [plus, minus, solver.carriers]
        solver.capture_fields[slot] = [solver.plus, solver.minus]


def finish(solver):
    """Choose up to 3 candidates, separated also across the circular RT seam.

    Each ~5 cm time bin retains its exact strongest moment. The global maximum
    is therefore exact. Secondary selected moments are bounded-bin candidates,
    not a promise of exact constrained top-3 over every individual time sample.
    """
    c = solver.config
    gap = math.ceil(SEPARATION_PS/c.dt_ps)
    chosen = []
    if solver.step_number-c.roundtrip_steps < solver.capture_start_step:
        # A legacy mid-RT restore has no earlier candidates. Wait for a full RT.
        solver.capture_events = []
        solver.capture_roundtrip = solver.step_number//c.roundtrip_steps
        return
    for slot in sorted(range(len(solver.capture_scores)),
                       key=lambda k: (-solver.capture_scores[k], solver.capture_steps[k])):
        if solver.capture_scores[slot] <= 0 or solver.capture_steps[slot] < 0:
            continue
        if all(min(abs(int(solver.capture_steps[slot]-solver.capture_steps[k])),
                   c.roundtrip_steps-abs(int(solver.capture_steps[slot]-solver.capture_steps[k]))) >= gap
               for k in chosen):
            chosen.append(slot)
            if len(chosen) == 3:
                break
    events = []
    for rank, slot in enumerate(chosen):
        solver.capture_completed_maps[rank] = solver.capture_maps[slot]
        solver.capture_completed_fields[rank] = solver.capture_fields[slot]
        step = int(solver.capture_steps[slot])
        fields = nearfield.reconstruct(solver, step, complex_fields=True)
        solver.near_completed_maps[rank] = np.abs(fields)**2
        solver.near_completed_fields[rank] = fields
        forward, backward = (float(a.sum()) for a in solver.capture_maps[slot, :2])
        events.append({"step": step, "time_ns": step*c.dt_ps/1000,
                       "within_roundtrip_ps": ((step-1) % c.roundtrip_steps+1)*c.dt_ps,
                       "total_intensity": float(solver.capture_scores[slot]),
                       "forward_intensity": forward, "backward_intensity": backward})
    solver.capture_events = events
    solver.capture_roundtrip = solver.step_number//c.roundtrip_steps
    solver.capture_phase_roundtrip = solver.capture_roundtrip if solver.step_number-c.roundtrip_steps >= solver.capture_phase_start_step else 0


def snapshot(solver, selection, diagnostics):
    events = []
    for i, event in enumerate(solver.capture_events):
        available = solver.capture_phase_roundtrip == solver.capture_roundtrip and solver.capture_phase_roundtrip > 0
        phases = {name: np.mod(np.angle(solver.capture_completed_fields[i,j][selection].astype(complex)), 2*np.pi).tolist()
                  for j,name in enumerate(("plus", "minus"))} if available else None
        events.append({**event, "phases":phases, "maps": {name: solver.capture_completed_maps[i, j][selection].tolist()
                                        for j, name in enumerate(("plus", "minus", "carriers"))},
                       "near_field": nearfield.payload(solver, solver.near_completed_maps[i],
                                                       selection[1].ravel(), diagnostics, fields=solver.near_completed_fields[i])})
    return {"events": events, "roundtrip": solver.capture_roundtrip,
            "minimum_separation_ps": SEPARATION_PS,
            "candidate_bin_ps": solver.config.roundtrip_steps*solver.config.dt_ps/len(solver.capture_scores),
            "method": "strongest moment per short time bin; separated candidate selection"}


def restore(solver, data, metadata):
    present = [name in data for name in CORE_ARRAYS]
    if not any(present):  # Old checkpoint: begin collecting on continuation.
        solver.capture_start_step = solver.step_number
        solver.capture_phase_start_step = solver.step_number
        return
    if not all(present):
        raise ValueError("Incomplete diode captures")
    for name in CORE_ARRAYS:
        value, expected = data[name], getattr(solver, name)
        if value.shape != expected.shape or value.dtype != expected.dtype or not np.isfinite(value).all():
            raise ValueError("Invalid diode capture array: " + name)
        setattr(solver, name, np.ascontiguousarray(value))
    events = metadata.get("capture_events")
    rt = metadata.get("capture_roundtrip")
    start = metadata.get("capture_start_step", 0)
    if (not isinstance(events, list) or len(events) > 3 or type(rt) is not int
            or not 0 <= rt <= solver.step_number//solver.config.roundtrip_steps
            or type(start) is not int or not 0 <= start <= solver.step_number):
        raise ValueError("Invalid diode capture metadata")
    keys = {"step", "time_ns", "within_roundtrip_ps", "total_intensity", "forward_intensity", "backward_intensity"}
    for event in events:
        if (not isinstance(event, dict) or set(event) != keys
                or any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in event.values())
                or type(event["step"]) is not int or event["step"] > solver.step_number):
            raise ValueError("Invalid diode capture event")
    if (np.any(solver.capture_steps < -1) or np.any(solver.capture_steps > solver.step_number)
            or np.any(solver.capture_scores < -1) or np.any(solver.capture_maps < 0)
            or np.any(solver.capture_completed_maps < 0)):
        raise ValueError("Invalid diode capture values")
    solver.capture_events, solver.capture_roundtrip = events, rt
    solver.capture_start_step = start

    phase_present = [name in data for name in FIELD_ARRAYS]
    if any(phase_present) and not all(phase_present):
        raise ValueError("Incomplete diode complex captures")
    if all(phase_present):
        for name in FIELD_ARRAYS:
            value = data[name]
            if value.shape != getattr(solver,name).shape or value.dtype != np.complex64 or not np.isfinite(value).all():
                raise ValueError("Invalid diode complex capture: " + name)
            setattr(solver,name,np.ascontiguousarray(value))
        phase_start = metadata.get("capture_phase_start_step")
        phase_rt = metadata.get("capture_phase_roundtrip")
        if type(phase_start) is not int or not 0 <= phase_start <= solver.step_number or type(phase_rt) is not int or phase_rt not in (0,rt):
            raise ValueError("Invalid diode phase capture metadata")
        solver.capture_phase_start_step, solver.capture_phase_roundtrip = phase_start, phase_rt
    else:
        solver.capture_phase_start_step = solver.step_number
        solver.capture_phase_roundtrip = 0
