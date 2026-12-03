"""Multi-round-trip output RF: real history, bandwidth, replay and startup."""
import json

import numpy as np
import pytest

from diodesim.config import Configuration
from diodesim.solver import TravelingWaveSolver


def make():
    return TravelingWaveSolver(Configuration.from_dict({"nx": 16, "nz": 20}))


def test_rf_resolves_subharmonic_across_roundtrips_and_wraps(tmp_path):
    s = make()
    n = s.config.roundtrip_steps
    # One intensity cycle per TWO round trips: impossible to measure from one RT.
    expected = None
    for rt in range(102):
        t = rt*n+np.arange(n)
        s.output_power[:] = 2+np.cos(2*np.pi*t/(2*n))
        s.step_number = (rt+1)*n
        s._record_rf_window()
        if rt == 2:
            expected = s.rf_history[2].copy()
    rf = s.rf_spectrum()
    peak = rf["x"][np.argmax(rf["y"])]
    assert peak == pytest.approx(1000/(2*n*s.config.dt_ps))
    assert rf["windows"] == 100
    assert rf["end_roundtrip"] == 102
    assert rf["duration_ns"] == pytest.approx(100*n*s.config.dt_ps/1000)
    assert rf["resolution_mhz"] == pytest.approx(1000/rf["duration_ns"])
    assert rf["resolution_mhz"] == pytest.approx(s.config.derived()["actual_fundamental_mhz"]/100)
    assert rf["max_windows"] == 100
    assert len(rf["x"]) > 400  # Previous ten-RT spectrum had only ~47 bins.
    assert min(rf["x"]) == 0 and max(rf["x"]) <= 1
    # Distinguish actual historical windows from repeated copies of the last RT.
    np.testing.assert_array_equal(s.rf_history[2], expected)
    s.save(tmp_path/"rf.npz")
    restored = TravelingWaveSolver.load(tmp_path/"rf.npz")
    assert restored.rf_windows == 102
    assert restored.rf_spectrum() == rf


def test_rf_startup_does_not_pad_or_invent_history(tmp_path):
    s = make()
    assert s.rf_spectrum()["x"] == []
    s.advance(s.config.roundtrip_steps)
    assert s.rf_windows == 1
    assert s.rf_spectrum()["windows"] == 1
    s.advance(3)
    assert s.rf_windows == 1  # Only complete RTs are recorded.
    path = tmp_path/"old.npz"
    s.save(path)
    # Exact old v4 checkpoint structure, before RF storage existed.
    with np.load(path, allow_pickle=False) as archive:
        arrays = {k: archive[k] for k in archive.files if k not in ("rf_history", "rf_filter_history", "capture_scores", "capture_steps", "capture_maps", "capture_completed_maps")}
    meta = json.loads(str(arrays["metadata"]))
    meta.pop("rf_windows")
    arrays["metadata"] = np.array(json.dumps(meta))
    np.savez(path, **arrays)
    old = TravelingWaveSolver.load(path)
    assert old.rf_spectrum()["windows"] == 0
    old.advance(old.config.roundtrip_steps-3)
    assert old.rf_spectrum()["windows"] == 1
    np.testing.assert_array_equal(old.rf_history[0], make()._reduce_rf_window(old.output_power))


def test_ten_window_checkpoint_migrates_real_history(tmp_path):
    s = make()
    n = s.config.roundtrip_steps
    s.step_number = 25*n
    path = tmp_path/"ten.npz"
    s.save(path)
    with np.load(path, allow_pickle=False) as archive:
        arrays = {k: archive[k] for k in archive.files}
    # Old ring after 25 RTs: rows 0..4 hold RT21..25, rows5..9 hold RT16..20.
    arrays["rf_history"] = np.repeat(np.array([21,22,23,24,25,16,17,18,19,20])[:,None], n, axis=1).astype(float)
    arrays.pop("rf_filter_history")
    for name in ("capture_scores", "capture_steps", "capture_maps", "capture_completed_maps"):
        arrays.pop(name)
    meta = json.loads(str(arrays["metadata"]))
    meta["rf_windows"] = 25
    arrays["metadata"] = np.array(json.dumps(meta))
    np.savez(path, **arrays)
    restored = TravelingWaveSolver.load(path)
    assert restored.rf_windows == 10
    np.testing.assert_allclose(restored.rf_history[:10,-1], np.arange(16,26))
    restored.output_power[:] = 26
    restored.step_number += n
    restored._record_rf_window()
    assert restored.rf_spectrum()["windows"] == 11
    np.testing.assert_allclose(restored.rf_history[:11,-1], np.arange(16,27))


def test_rf_sampling_limits_coarse_grid_and_reduces_fine_grid():
    from diodesim.config import rf_sampling
    bins, group = rf_sampling(100003, .0465)
    assert 950 < 100003/bins <= 1000
    assert 950 < group <= 1000
    assert bins*100*8 < 100_000
    bins, group = rf_sampling(1594, 2.917)
    assert 1594*2.917/bins <= 50
    assert group < 1000  # Do not destroy the GHz band on a coarse solver grid.


def test_rf_filter_preserves_passband_and_suppresses_alias():
    def amplitude(frequency):
        s = make()
        n = s.config.roundtrip_steps
        chunks = []
        for rt in range(4):
            time_ns = (rt*n+np.arange(n))*s.config.dt_ps/1000
            chunks.append(s._reduce_rf_window(2+np.cos(2*np.pi*frequency*time_ns)))
        return np.std(np.concatenate(chunks)[20:])
    s = make()
    sample_rate = 1000*s.rf_bins/(s.config.roundtrip_steps*s.config.dt_ps)
    low = amplitude(.43)
    high = amplitude(sample_rate-.43)  # Would alias directly onto 0.43 GHz.
    assert low > .65  # Nearly unchanged unit-amplitude sine (RMS ~0.707).
    assert high/low < 1e-4


def test_rf_filter_checkpoint_continuation_is_exact(tmp_path):
    s = make()
    n = s.config.roundtrip_steps
    s.output_power[:] = np.arange(n) % 31
    s.step_number = n
    s._record_rf_window()
    s.save(tmp_path/"filter.npz")
    restored = TravelingWaveSolver.load(tmp_path/"filter.npz")
    for solver in (s, restored):
        solver.output_power[:] = np.arange(n) % 17
        solver.step_number += n
        solver._record_rf_window()
    np.testing.assert_array_equal(restored.rf_history, s.rf_history)
    np.testing.assert_array_equal(restored.rf_filter_history, s.rf_filter_history)
    assert restored.rf_spectrum() == s.rf_spectrum()
