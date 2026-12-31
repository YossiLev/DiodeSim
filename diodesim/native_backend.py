"""Optional native time-loop adapter; Python owns all checkpointable arrays."""
import ctypes as ct
import os
from pathlib import Path

import numpy as np

from . import captures

CALLBACK = ct.CFUNCTYPE(ct.c_int, ct.c_int)


class Arm(ct.Structure):
    _fields_ = [(name, ct.c_void_p) for name in ("buffer", "history", "cache")] + [
        (name, ct.c_int) for name in ("length", "taps", "block", "index", "hindex", "cindex", "bypass")]


class State(ct.Structure):
    _fields_ = [(name, ct.c_int) for name in ("nx", "nz", "nt", "threads", "substeps", "capture_bins",
                                            "near_stride", "near_slots", "geometry", "record_count", "lossless")] + [
        ("step", ct.c_int64)] + [(name, ct.c_double) for name in
        ("dt", "dz", "noise", "extract", "dx")] + [
        ("a", ct.c_void_p * 47), ("arms", Arm * 2), ("rng", ct.c_void_p * 2), ("call", CALLBACK)]


def load_library():
    mode = os.environ.get("DIODESIM_BACKEND", "auto")
    if mode not in ("auto", "python", "c"):
        raise ValueError("DIODESIM_BACKEND must be auto, python, or c")
    if mode == "python":
        return None
    try:
        lib = ct.CDLL(str(Path(__file__).with_name("native") / "engine.so"))
    except OSError:
        if mode == "c":
            raise RuntimeError("C backend unavailable; run python -m diodesim.build_native") from None
        return None
    try:
        abi = lib.diodesim_abi_version
    except AttributeError:
        abi = None
    if abi is not None:
        abi.restype = ct.c_int
    if abi is None or abi() != 12:
        if mode == "c":
            raise RuntimeError("C engine interface differs; rebuild with this Python interpreter")
        return None
    lib.diodesim_numpy_version.restype = ct.c_char_p
    if lib.diodesim_numpy_version().decode() != np.__version__:
        if mode == "c":
            raise RuntimeError("Rebuild C backend with this Python/NumPy: python -m diodesim.build_native")
        return None
    lib.diodesim_fftw_version.restype = ct.c_char_p
    lib.diodesim_advance.argtypes = [ct.POINTER(State), ct.c_int64]
    lib.diodesim_advance.restype = ct.c_int
    return lib


def advance(solver, steps, progress=None):
    c = solver.config
    lib = solver._native
    gain = solver.gain_mask[:, None]
    shape = solver.carriers.shape
    bias = c.absorber_bias_v/4.8
    gain_tau,absorber_tau = c.recovery_times_ps

    def grid(value):
        return np.ascontiguousarray(np.broadcast_to(value, shape), dtype=np.float64)

    enabled = np.where(gain, solver.test_options["gain_enabled"], solver.test_options["absorber_enabled"])
    passive = solver.test_options["passive_losses_enabled"]
    constants = [grid(1/np.where(gain, gain_tau, absorber_tau/bias**2)),
        grid(np.where(enabled, np.where(gain,c.gain_saturation_ps,c.absorber_saturation_ps), np.inf)),
        grid(np.where(gain, solver.pump/gain_tau, 0)*solver.stripe),
        grid(~gain), grid(np.where(gain, c.alpha_gain, c.alpha_absorber)*enabled),
        grid(np.where(gain, c.gain_coefficient_mm, c.absorption_coefficient_mm*bias)*solver.stripe*enabled),
        grid(np.where(gain, -.3*c.gain_coefficient_mm, -c.absorption_coefficient_mm*bias)*solver.stripe*enabled
             - (c.internal_loss_mm+(1-solver.stripe)*3 if passive else 0))]
    x = solver.x_um*1e-6
    phase = lambda value: (np.ones(c.nx, dtype=complex) if c.arm_mode == "delay_only" or c.optics_geometry is not None
                           else np.exp(.5j*solver.kvac*value*x*x))
    arrays = [getattr(solver, name) for name in ("plus", "minus", "carriers", "output",
        "output_power", "profiles", "profile_sums", "last_fields", "moments", "moment_sums")]
    arrays += [solver.stripe, solver.edge, solver.diffract, solver.channel_kx, solver.channel_x] + constants + [
        phase(c.left_c_inv_m), phase(c.right_c_inv_m),
        solver.arm_transfer(c.left_b_m/2), solver.arm_transfer(c.right_b_m/2),
        phase(c.left_c_inv_m/2), phase(c.right_c_inv_m/2),
        solver.plus_history, solver.minus_history, solver.capture_scores, solver.capture_steps,
        solver.capture_maps, np.zeros(c.nz), solver.near_trace,
        solver.mirror_operators["left"].operator if solver.mirror_operators else np.zeros((c.nx,c.nx),complex),
        solver.mirror_operators["right"].operator if solver.mirror_operators else np.zeros((c.nx,c.nx),complex)]
    sink = getattr(solver, "_animation_sink", None)
    arrays += ([sink.starts, sink.lengths, sink.offsets, sink.frames] if sink is not None else
               [np.zeros(1, dtype=np.int64)]*3 + [np.zeros(1, dtype=np.float32)])
    arrays += [solver.capture_fields, sink.phases if sink is not None else np.zeros(1,dtype=np.float32)]
    arrays += [solver.probe_traces, solver.probe_indices,
               solver.mirror_screen_profiles, solver.mirror_screen_sums]
    if any(not a.flags.c_contiguous for a in arrays):
        raise ValueError("Native arrays must be contiguous")
    threads = int(os.environ.get("DIODESIM_THREADS", str(min(6, os.cpu_count() or 1))))
    if not 1 <= threads <= 32:
        raise ValueError("DIODESIM_THREADS must be from 1 to 32")
    state = State(lossless=int(not passive), record_count=len(sink.starts) if sink is not None else 0, geometry=int(bool(solver.mirror_operators)), capture_bins=len(solver.capture_scores), substeps=c.temporal_substeps, threads=threads, nx=c.nx, nz=c.nz, nt=c.roundtrip_steps, step=solver.step_number,
                  near_stride=solver.near_stride, near_slots=len(solver.near_trace),
                  dt=c.dt_ps, dz=c.length_mm/c.nz, noise=c.noise_amplitude,
                  extract=c.output_fraction if passive else 0, dx=c.window_width_um/c.nx)
    for i, a in enumerate(arrays):
        state.a[i] = a.ctypes.data
    arms = [solver.left, solver.right]
    for i, arm in enumerate(arms):
        state.arms[i] = Arm(arm.buffer.ctypes.data, arm.history.ctypes.data, arm.cache.ctypes.data,
            len(arm.buffer), len(arm.kernel), arm.block_size, arm.index, arm.hindex, arm.cache_index, int(arm.delay_only))
    for side, rng in enumerate((solver.rng_plus, solver.rng_minus)):
        state.rng[side] = rng.bit_generator.ctypes.bit_generator.value
    error = []

    def synchronize():
        solver.step_number = state.step
        for i, arm in enumerate(arms):
            arm.index, arm.hindex, arm.cache_index = (state.arms[i].index,
                state.arms[i].hindex, state.arms[i].cindex)

    @CALLBACK
    def callback(event):
        try:
            if event < 2:
                arm, native = arms[event], state.arms[event]
                arm.index, arm.hindex = native.index, native.hindex
                arm._refill()
                native.cindex = 0
            elif event == 3:
                synchronize()
                captures.finish(solver)
                solver._record_rf_window()
                energy = float((solver.output_power*c.window_width_um/c.nx).sum()*c.dt_ps)
                solver.history.append([state.step//c.roundtrip_steps, energy])
                solver.history[:] = solver.history[-10_000:]
            elif progress is not None:
                synchronize()
                progress()
            return 0
        except BaseException as exc:
            error.append(exc)
            return 1

    state.call = callback
    with solver.rng_plus.bit_generator.lock, solver.rng_minus.bit_generator.lock:
        result = lib.diodesim_advance(ct.byref(state), steps)
    synchronize()
    if error:
        raise error[0]
    if result == -1:
        raise MemoryError("Native FFT scratch allocation/plan failed")
    if result:
        raise FloatingPointError("Field overflow: reduce coefficients or refine the grid")
