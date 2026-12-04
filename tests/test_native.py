"""Compare complete native trajectories against the Python reference engine."""
import numpy as np
import pytest

from diodesim.config import Configuration
from diodesim.solver import TravelingWaveSolver


def make(monkeypatch, backend, **config):
    monkeypatch.setenv("DIODESIM_BACKEND", backend)
    try:
        return TravelingWaveSolver(Configuration.from_dict({"nx": 16, "nz": 20, **config}))
    except RuntimeError as exc:
        if backend == "c":
            pytest.skip(str(exc))
        raise


@pytest.mark.parametrize("updates", [{}, {"nx": 31, "orientation": "absorber_left",
    "left_c_inv_m": 0.2, "right_c_inv_m": -0.3, "grating_gdd_ps2": -2}])
def test_complete_roundtrips_match_python(monkeypatch, updates):
    reference = make(monkeypatch, "python", **updates)
    native = make(monkeypatch, "c", **updates)
    reference.advance_roundtrips(n_roundtrips=2)
    native.advance_roundtrips(n_roundtrips=2)
    assert native.step_number == reference.step_number == 2*reference.config.roundtrip_steps
    for name in ("plus", "minus", "carriers", "output", "output_power", "profiles",
                 "profile_sums", "moments", "moment_sums", "last_fields", "history", "rf_history", "rf_filter_history", "capture_scores", "capture_steps", "capture_maps", "capture_completed_maps"):
        np.testing.assert_allclose(getattr(native, name), getattr(reference, name),
                                   atol=1e-13, rtol=2e-10, err_msg=name)
    assert native.rf_windows == reference.rf_windows == 2
    assert [e["step"] for e in native.capture_events] == [e["step"] for e in reference.capture_events]
    np.testing.assert_allclose(native.near_trace, reference.near_trace, atol=1e-10, rtol=2e-7)
    np.testing.assert_allclose(native.near_completed_maps, reference.near_completed_maps, atol=1e-13, rtol=5e-7)
    # Exact stream identity, even though FFTs differ slightly in roundoff.
    for name in ("rng_plus", "rng_minus"):
        assert getattr(native, name).bit_generator.state == getattr(reference, name).bit_generator.state
    for side in ("left", "right"):
        a, b = getattr(native, side), getattr(reference, side)
        assert (a.index, a.hindex, a.cache_index) == (b.index, b.hindex, b.cache_index)
        for name in ("buffer", "history", "cache"):
            np.testing.assert_allclose(getattr(a, name), getattr(b, name), atol=1e-13, rtol=2e-10)


def test_native_batching_progress_and_checkpoint_are_exact(monkeypatch, tmp_path):
    batched = make(monkeypatch, "c")
    split = make(monkeypatch, "c")
    seen = []
    batched.advance_roundtrips(2, progress=lambda: seen.append(batched.step_number))
    assert seen and seen == sorted(set(seen))
    assert seen[0] == 64
    split.advance_roundtrips(1)
    split.save(tmp_path/"native.npz")
    resumed = TravelingWaveSolver.load(tmp_path/"native.npz")
    assert resumed.replay_warning is None
    resumed.advance_roundtrips(1)
    for name in ("plus", "minus", "carriers", "output", "profiles", "moments"):
        assert np.array_equal(getattr(batched, name), getattr(resumed, name)), name
    assert resumed.history == batched.history
    assert seen[-1] <= batched.step_number


@pytest.mark.parametrize("updates", [{"nx": 16}, {"nx": 31, "orientation": "absorber_left",
    "grating_gdd_ps2": -1, "left_c_inv_m": .3, "right_c_inv_m": -.2}])
def test_complete_native_roundtrip_matches_reference(monkeypatch, updates):
    reference = make(monkeypatch, "python", nz=20, **updates)
    native = make(monkeypatch, "c", nz=20, **updates)
    reference.advance_roundtrips(1)
    native.advance_roundtrips(1)
    assert native.step_number == reference.step_number == native.config.roundtrip_steps
    for name in ("plus", "minus", "carriers", "output", "output_power", "profiles", "moments", "last_fields"):
        np.testing.assert_allclose(getattr(native, name), getattr(reference, name), rtol=1e-9, atol=1e-13)
    for direction in ("plus", "minus"):
        assert getattr(native, "rng_"+direction).bit_generator.state == getattr(reference, "rng_"+direction).bit_generator.state
    for side in ("left", "right"):
        a, b = getattr(native, side), getattr(reference, side)
        assert (a.index, a.hindex, a.cache_index) == (b.index, b.hindex, b.cache_index)
        np.testing.assert_allclose(a.buffer, b.buffer, rtol=1e-9, atol=1e-13)
    np.testing.assert_allclose(native.history, reference.history, rtol=1e-9, atol=1e-13)


def test_threaded_grid_matches_python_and_resumes_mid_block(monkeypatch, tmp_path):
    reference = make(monkeypatch, "python", nz=240, nx=32)
    native = make(monkeypatch, "c", nz=240, nx=32)
    monkeypatch.setenv("DIODESIM_THREADS", "4")
    reference.advance(1100)
    native.advance(1100)
    for name in ("plus", "minus", "carriers", "output"):
        np.testing.assert_allclose(getattr(native, name), getattr(reference, name), atol=1e-13, rtol=2e-10)
    native.save(tmp_path/"partial.npz")
    resumed = TravelingWaveSolver.load(tmp_path/"partial.npz")
    native.advance(101)
    resumed.advance(101)
    assert np.array_equal(native.plus, resumed.plus)
    assert np.array_equal(native.left.cache, resumed.left.cache)


@pytest.mark.parametrize("value", [0, -1, True, 1.2, 10001])
def test_rejects_invalid_roundtrip_increments(monkeypatch, value):
    solver = make(monkeypatch, "python")
    with pytest.raises(ValueError, match="n_roundtrips"):
        solver.advance_roundtrips(value)


@pytest.mark.parametrize("nx", [31, 32])
@pytest.mark.parametrize("threads", [2, 3, 4, 6])
def test_pipeline_is_bitwise_independent_of_thread_count(monkeypatch, nx, threads):
    serial = make(monkeypatch, "c", nz=240, nx=nx)
    threaded = make(monkeypatch, "c", nz=240, nx=nx)
    monkeypatch.setenv("DIODESIM_THREADS", "1")
    serial.advance(257)
    monkeypatch.setenv("DIODESIM_THREADS", str(threads))
    threaded.advance(257)
    for name in ("plus", "minus", "carriers", "output", "last_fields", "moment_sums"):
        np.testing.assert_array_equal(getattr(serial, name), getattr(threaded, name), err_msg=name)
    assert serial.rng_plus.bit_generator.state == threaded.rng_plus.bit_generator.state
    assert serial.rng_minus.bit_generator.state == threaded.rng_minus.bit_generator.state


def test_native_optimized_math_keeps_overflow_detection(monkeypatch):
    solver = make(monkeypatch, "c")
    solver.plus[:] = 1e308
    with pytest.raises(FloatingPointError, match="overflow"):
        solver.advance(1)
