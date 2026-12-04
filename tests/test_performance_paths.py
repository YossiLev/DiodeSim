"""Numerical equivalence, causality, and diagnostic scheduling regressions."""
import json

import numpy as np
import pytest

from diodesim import captures, nearfield
from diodesim.config import Configuration
from diodesim.solver import DelayArm, TravelingWaveSolver


class DirectArm:
    """Original sample-by-sample FIR, retained only as a numerical oracle."""
    def __init__(self, arm):
        self.kernel = arm.kernel.copy()
        self.transfer = arm.transfer.copy()
        self.buffer = arm.buffer.copy()
        self.history = arm.history.copy()
        self.index, self.hindex = arm.index, arm.hindex

    def step(self, incoming):
        delayed = self.buffer[self.index].copy()
        self.buffer[self.index] = incoming
        self.index = (self.index+1) % len(self.buffer)
        if len(self.kernel) > 1:
            self.history[self.hindex] = delayed
            order = (self.hindex-np.arange(len(self.kernel))) % len(self.kernel)
            delayed = np.sum(self.history[order]*self.kernel[:, None], axis=0)
            self.hindex = (self.hindex+1) % len(self.kernel)
        return np.fft.ifft(np.fft.fft(delayed)*self.transfer)


@pytest.mark.parametrize("taps,delay,steps", [(1, 80, 700), (9, 150, 700),
    (129, 1800, 5000), (3103, 5000, 4200)])
def test_fft_arm_matches_direct_fir_with_feedback_and_ring_wraps(taps, delay, steps):
    rng = np.random.default_rng(991)
    kernel = (rng.normal(size=taps)+1j*rng.normal(size=taps))/taps
    if taps == 1:
        kernel[0] = 1  # The original unfiltered arm uses a unit impulse.
    transfer = np.exp(1j*rng.normal(size=2))
    arm = DelayArm(delay, 2, transfer, kernel)
    arm.buffer[:] = rng.normal(size=arm.buffer.shape)+1j*rng.normal(size=arm.buffer.shape)
    arm.history[:] = rng.normal(size=arm.history.shape)+1j*rng.normal(size=arm.history.shape)
    arm.index, arm.hindex = len(arm.buffer)-15, taps//3
    reference = DirectArm(arm)
    raw = rng.normal(size=(steps, 2))+1j*rng.normal(size=(steps, 2))
    fast, direct = [], []
    previous_fast = previous_direct = np.zeros(2, dtype=complex)
    for row in raw:
        # Coupled feedback prevents hiding any additional block latency.
        previous_fast = arm.step(row+.1*previous_fast)
        previous_direct = reference.step(row+.1*previous_direct)
        fast.append(previous_fast)
        direct.append(previous_direct)
    np.testing.assert_allclose(fast, direct, rtol=2e-12, atol=2e-12)
    assert arm.index == reference.index
    assert arm.hindex == reference.hindex


def test_light_snapshot_and_cached_analysis_do_not_run_temporal_ffts(monkeypatch):
    solver = TravelingWaveSolver(Configuration.from_dict({"nx": 16, "nz": 20}))
    solver.advance(40)
    full = solver.snapshot(compression_gdd=-2)

    def guard(transform):
        def checked(values, *args, **kwargs):
            if len(values) == solver.config.roundtrip_steps:
                raise AssertionError("Full-round-trip FFT requested on the live/cached path")
            return transform(values, *args, **kwargs)
        return checked

    with monkeypatch.context() as patch:
        for name in ("fft", "ifft", "rfft"):
            patch.setattr(np.fft, name, guard(getattr(np.fft, name)))
        assert solver.snapshot(compression_gdd=-2) == full
    solver.advance(3)
    with monkeypatch.context() as patch:
        for name in ("fft", "ifft", "rfft"):
            patch.setattr(np.fft, name, guard(getattr(np.fft, name)))
        live = solver.snapshot(compression_gdd=4, diagnostics=False)
    assert live["step"] == 43
    assert live["analysis"] == {"step": 40, "roundtrip": 40/solver.config.roundtrip_steps,
        "deferred": True, "current": False, "requested_compression_gdd_ps2": 4}
    assert live["spectrum"] == full["spectrum"]
    assert live["compression_gdd_ps2"] == -2
    refreshed = solver.snapshot(compression_gdd=4)
    assert refreshed["analysis"]["current"]
    assert refreshed["analysis"]["step"] == 43


def test_preview_is_small_and_does_not_change_resolution_or_invent_analysis():
    solver = TravelingWaveSolver(Configuration.from_dict({"nx": 16, "nz": 240}))
    before = solver.plus.copy()
    live = solver.snapshot(diagnostics=False)
    assert live["preview"]
    assert len(live["maps"]["plus"]) == len(live["axes"]["z_mm"]) == 160
    assert solver.plus.shape == (240, 16)
    assert np.array_equal(before, solver.plus)
    assert live["analysis"]["step"] is None
    assert live["spectrum"] == {"x": [], "y": []}
    json.dumps(live, allow_nan=False)


def test_imports_version_two_checkpoints_and_preserves_new_cache(tmp_path):
    solver = TravelingWaveSolver(Configuration.from_dict({"nx": 16, "nz": 20}))
    solver.advance(1800)
    path = tmp_path/"new.npz"
    solver.save(path)
    with np.load(path, allow_pickle=False) as archive:
        values = {k: archive[k].copy() for k in archive.files
                  if k not in ("left_cache", "right_cache", "output_power", "plus_history", "minus_history", "rf_history", "rf_filter_history", *captures.ARRAYS, *nearfield.ARRAYS)}
    meta = json.loads(str(values["metadata"]))
    meta["schema"], meta["solver"] = 1, "traveling-wave-normalized-2"
    for side in ("left", "right"):
        meta["arms"][side].pop("cache_index")
    values["metadata"] = np.array(json.dumps(meta))
    legacy_path = tmp_path/"legacy.npz"
    np.savez_compressed(legacy_path, **values)
    imported = TravelingWaveSolver.load(legacy_path)
    assert "version-2" in imported.replay_warning
    assert imported.step_number == solver.step_number
    imported.advance(1200)
    solver.advance(1200)
    np.testing.assert_allclose(imported.plus, solver.plus, rtol=1e-10, atol=1e-14)
    np.testing.assert_allclose(imported.minus, solver.minus, rtol=1e-10, atol=1e-14)
    # New-format checkpointing must preserve a partially consumed FFT block exactly.
    solver.save(path)
    resumed = TravelingWaveSolver.load(path)
    solver.advance(1400)
    resumed.advance(1400)
    assert np.array_equal(resumed.plus, solver.plus)
    assert np.array_equal(resumed.left.cache, solver.left.cache)
    assert resumed.left.cache_index == solver.left.cache_index
