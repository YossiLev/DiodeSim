import json

import numpy as np
import pytest

from diodesim.config import Configuration
from diodesim.solver import DelayArm, TravelingWaveSolver, decimate, m_squared


def small(**updates):
    return Configuration.from_dict({"nx": 16, "nz": 20, **updates})


def test_geometry_and_delay_budget():
    c = Configuration.from_dict({"nz": 1200})
    assert c.dt_ps == pytest.approx(.04864, rel=.001)
    assert sum(c.delay_steps)+2*c.nz == c.roundtrip_steps
    midpoint = c.changed(collision_mm=2.5)
    assert abs(midpoint.delay_steps[0]-midpoint.delay_steps[1]) <= 1
    assert c.delay_steps[0] < c.delay_steps[1]
    assert c.derived()["absorber_cells"] == 120


@pytest.mark.parametrize("updates", [{"seed": -1}, {"nx": 1.2}, {"nz": True},
    {"output_fraction": 1.2}, {"gain_current_a": float("nan")}, {"orientation": "other"},
    {"window_width_um": 20}, {"collision_mm": 10000}, {"made_up": 1},
    {"nx": 256, "nz": 1200}])
def test_rejects_bad_or_oversized_configuration(updates):
    with pytest.raises(ValueError):
        Configuration.from_dict(updates)


def test_orientation_moves_material_not_optical_domain():
    right = TravelingWaveSolver(small())
    left = TravelingWaveSolver(small(orientation="absorber_left"))
    assert np.array_equal(right.gain_mask, left.gain_mask[::-1])
    assert np.array_equal(right.x_um, left.x_um)
    assert np.array_equal(right.z_mm, left.z_mm)
    assert right.gain_mask[0] and not right.gain_mask[-1]


def test_no_seeded_pulses_or_fields_when_noise_is_zero():
    s = TravelingWaveSolver(small(noise_amplitude=0))
    s.advance(100)
    assert np.count_nonzero(s.plus) == np.count_nonzero(s.minus) == 0
    assert s.snapshot()["metrics"]["fwhm_ps"] is None


def test_gain_depletion_is_shared_by_both_directions():
    a = TravelingWaveSolver(small(noise_amplitude=0))
    b = TravelingWaveSolver(small(noise_amplitude=0))
    a.plus[:] = 1
    b.minus[:] = 1
    before = a.carriers.copy()
    a.advance(1)
    b.advance(1)
    assert np.array_equal(a.carriers, b.carriers)
    assert np.all(a.carriers[a.gain_mask] <= before[a.gain_mask])
    assert np.any(a.carriers[~a.gain_mask] > before[~a.gain_mask])


def test_checkpoint_continuation_is_bitwise_equal(tmp_path):
    original = TravelingWaveSolver(small())
    original.advance(original.config.roundtrip_steps+173)
    path = tmp_path/"checkpoint.npz"
    original.save(path)
    resumed = TravelingWaveSolver.load(path)
    original.advance(212)
    resumed.advance(212)
    for attr in ["plus", "minus", "carriers", "output", "profiles", "profile_sums"]:
        assert np.array_equal(getattr(original, attr), getattr(resumed, attr)), attr
    for side in ["left", "right"]:
        for attr in ["history", "buffer"]:
            assert np.array_equal(getattr(getattr(original, side), attr), getattr(getattr(resumed, side), attr))
    assert original.snapshot(include_m2=True) == resumed.snapshot(include_m2=True)
    assert original.snapshot(include_m2=True)["channels"]["left_in"]["m2"] is not None


def test_independent_noise_realizations():
    a = TravelingWaveSolver(small(seed=1))
    b = TravelingWaveSolver(small(seed=2))
    assert not np.array_equal(a.plus, b.plus)
    assert not np.array_equal(a.plus, a.minus)


def test_delay_includes_filter_center_delay():
    kernel = np.zeros(9, dtype=complex)
    kernel[4] = 1
    arm = DelayArm(150, 1, np.ones(1), kernel)
    result = [arm.step(np.array([1 if i == 0 else 0]))[0] for i in range(160)]
    assert np.argmax(np.abs(result)) == 150
    assert np.sum(np.abs(result)) == pytest.approx(1)


def test_gaussian_second_moments_and_tilt():
    x = np.linspace(-100e-6, 100e-6, 256, endpoint=False)
    e = np.exp(-(x/15e-6)**2)
    assert m_squared(e, x) == pytest.approx(1, abs=1e-9)
    assert m_squared(e*np.exp(1j*x*1e5), x) == pytest.approx(1, abs=1e-8)
    assert m_squared(np.zeros(256), x) is None


def test_peak_preserving_display_and_json_output():
    x = np.arange(10000)
    y = np.zeros(10000)
    y[127] = 1
    assert max(decimate(x, y, peak=True)["y"]) == 1
    s = TravelingWaveSolver(small())
    s.advance(5)
    json.dumps(s.snapshot(include_m2=True), allow_nan=False)


def test_population_remains_bounded_for_strong_fields():
    s = TravelingWaveSolver(small(noise_amplitude=0))
    s.plus[:] = 100
    s.minus[:] = 100
    s.advance(10)
    assert np.min(s.carriers) >= 0
    assert np.max(s.carriers) <= 1
