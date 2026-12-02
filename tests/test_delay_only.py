"""Delay-only experiment: exact field transport without any arm operator."""
import numpy as np
import pytest

from diodesim.config import Configuration
from diodesim.solver import DelayArm, TravelingWaveSolver


def solver(monkeypatch, backend, **updates):
    monkeypatch.setenv("DIODESIM_BACKEND", backend)
    try:
        return TravelingWaveSolver(Configuration.from_dict({"nx": 16, "nz": 20,
            "arm_mode": "delay_only", "left_b_m": .2, "right_b_m": -.1,
            "left_c_inv_m": 3, "right_c_inv_m": -4, **updates}))
    except RuntimeError as exc:
        if backend == "c":
            pytest.skip(str(exc))
        raise


def test_delay_only_impulse_has_exact_delay_and_no_fft(monkeypatch):
    delay = 37
    arm = DelayArm(delay, 2, np.array([2j, 3]), np.ones(11), delay_only=True)
    def forbidden(*a, **kw):
        raise AssertionError("Arm bypass must perform no FFT/refill")
    monkeypatch.setattr(arm, "_refill", forbidden)
    monkeypatch.setattr(np.fft, "fft", forbidden)
    monkeypatch.setattr(np.fft, "ifft", forbidden)
    rng = np.random.default_rng(13)
    inputs = rng.normal(size=(5*delay, 2))+1j*rng.normal(size=(5*delay, 2))
    actual = np.array([arm.step(row) for row in inputs])
    assert np.array_equal(actual[:delay], np.zeros((delay, 2)))
    assert np.array_equal(actual[delay:], inputs[:-delay])
    assert len(arm.buffer) == delay


@pytest.mark.parametrize("backend", ["python", "c"])
def test_returns_preserve_complex_field_with_only_output_loss(monkeypatch, backend, tmp_path):
    s = solver(monkeypatch, backend)
    left = np.linspace(1, 2, s.config.nx)*(1+2j)
    right = np.linspace(2, 3, s.config.nx)*(2-1j)
    s.left.buffer[0] = left
    s.right.buffer[0] = right
    for arm in (s.left, s.right):
        def forbidden():
            raise AssertionError("Native bypass must not refill arm blocks")
        monkeypatch.setattr(arm, "_refill", forbidden)
    s.advance(1)
    np.testing.assert_array_equal(s.last_fields[2], left)
    np.testing.assert_allclose(s.last_fields[4], np.sqrt(1-s.config.output_fraction)*right, rtol=1e-15)
    np.testing.assert_allclose(s.last_fields[6], np.sqrt(s.config.output_fraction)*right, rtol=1e-15)
    assert sum(s.config.delay_steps)+2*s.config.nz == s.config.roundtrip_steps
    assert s.config.filter_taps == 1
    # Roundtrip and wrapped delay state must survive persistence exactly.
    s.advance(s.config.roundtrip_steps+17)
    s.save(tmp_path/"delay.npz")
    resumed = TravelingWaveSolver.load(tmp_path/"delay.npz")
    s.advance(111)
    resumed.advance(111)
    for name in ("plus", "minus", "carriers", "output", "profile_sums"):
        np.testing.assert_array_equal(getattr(s, name), getattr(resumed, name))
    assert resumed.config.arm_mode == "delay_only"


def test_native_bypass_matches_python_ignores_arm_parameters(monkeypatch):
    reference = solver(monkeypatch, "python")
    native = solver(monkeypatch, "c", grating_gdd_ps2=-99, left_b_m=0, right_b_m=0,
                    left_c_inv_m=0, right_c_inv_m=0, filter_bandwidth_thz=.1)
    reference.advance_roundtrips(1)
    native.advance_roundtrips(1)
    for name in ("plus", "minus", "carriers", "output", "profiles", "moments"):
        np.testing.assert_allclose(getattr(native, name), getattr(reference, name), rtol=1e-9, atol=1e-13)


def test_invalid_mode_is_rejected_and_old_configuration_defaults_to_full():
    assert Configuration.from_dict({}).arm_mode == "full"
    with pytest.raises(ValueError, match="arm_mode"):
        Configuration.from_dict({"arm_mode": "unknown"})
