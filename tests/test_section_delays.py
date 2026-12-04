"""Independent temporal sampling and section spacing: timing and physics checks."""
import json

import numpy as np
import pytest

from diodesim import captures, nearfield
from diodesim.config import Configuration
from diodesim.solver import TravelingWaveSolver


def make(monkeypatch, backend="c", **updates):
    monkeypatch.setenv("DIODESIM_BACKEND", backend)
    try:
        return TravelingWaveSolver(Configuration.from_dict({"nz": 20, "nx": 16,
            "temporal_substeps": 5, "arm_mode": "delay_only", **updates}))
    except RuntimeError as exc:
        if backend == "c":
            pytest.skip(str(exc))
        raise


@pytest.mark.parametrize("mode", ["full", "delay_only"])
def test_native_matches_python_and_checkpoint_with_partial_section_ring(monkeypatch, tmp_path, mode):
    native = make(monkeypatch, arm_mode=mode)
    reference = make(monkeypatch, "python", arm_mode=mode)
    steps = native.config.roundtrip_steps+73
    native.advance(steps)
    reference.advance(steps)
    for name in ("plus", "minus", "carriers", "plus_history", "minus_history", "output", "moment_sums"):
        np.testing.assert_allclose(getattr(native, name), getattr(reference, name), rtol=2e-10, atol=1e-13)
    assert native.rng_plus.bit_generator.state == reference.rng_plus.bit_generator.state
    assert native.rng_minus.bit_generator.state == reference.rng_minus.bit_generator.state
    monkeypatch.setenv("DIODESIM_BACKEND", "c")
    native.save(tmp_path/"section.npz", compressed=False)
    restored = TravelingWaveSolver.load(tmp_path/"section.npz")
    native.advance(153)
    restored.advance(153)
    for name in ("plus", "minus", "carriers", "plus_history", "minus_history", "output"):
        np.testing.assert_array_equal(getattr(native, name), getattr(restored, name))


@pytest.mark.parametrize("k", [1, 2, 5, 10])
def test_exact_cavity_roundtrip_delay_including_section_centers(monkeypatch, k):
    s = make(monkeypatch, temporal_substeps=k, stripe_width_um=450, noise_amplitude=0, output_fraction=0,
             gain_coefficient_mm=0, absorption_coefficient_mm=0, internal_loss_mm=0)
    s.edge[:] = 1
    s.diffract[:] = 1
    s.plus[0] = 1
    if k > 1:
        s.plus_history[-1, 0] = 1
    # Exactly one isolated pulse, with unity optical roundtrip transfer.
    s.advance(s.config.roundtrip_steps-1)
    np.testing.assert_allclose(s.plus[0], 0, atol=1e-14)
    s.advance(1)
    np.testing.assert_allclose(s.plus[0], 1, atol=1e-14)


@pytest.mark.parametrize("nz,k", [(100, 1), (50, 2), (20, 5)])
def test_linear_complex_gain_and_diffraction_match_analytic_transfer(monkeypatch, nz, k):
    s = make(monkeypatch, nz=nz, temporal_substeps=k, nx=32, stripe_width_um=450,
             noise_amplitude=0, output_fraction=1, gain_saturation_ps=1e7,
             absorber_saturation_ps=1e7)
    s.edge[:] = 1
    c = s.config
    field = 1e-9*np.exp(2j*np.pi*np.arange(c.nx)/c.nx)
    s.left.buffer[0] = field
    # Incoming impulse gets the material factor at every section exactly once.
    arrival = (c.nz-1)*k
    s.advance(arrival)
    np.testing.assert_allclose(s.plus[-1], 0, atol=1e-25)
    s.advance(1)
    g = np.where(s.gain_mask, c.gain_coefficient_mm*(s.pump-.3), -c.absorption_coefficient_mm)-c.internal_loss_mm
    alpha = np.where(s.gain_mask, c.alpha_gain, c.alpha_absorber)
    medium = np.exp(.5*c.length_mm/c.nz*np.sum(g*(1-1j*alpha)))
    diffraction = np.exp(-1j*s.kx[1]**2*c.length_mm*1e-3/(2*s.kvac*c.effective_index))
    np.testing.assert_allclose(s.plus[-1], field*medium*diffraction, rtol=2e-12, atol=1e-23)


def test_old_v3_checkpoint_import_preserves_reference_scheme(monkeypatch, tmp_path):
    s = make(monkeypatch, temporal_substeps=1)
    s.advance(53)
    path = tmp_path/"current.npz"
    s.save(path)
    with np.load(path, allow_pickle=False) as archive:
        arrays = {name: archive[name] for name in archive.files
                  if name not in ("plus_history", "minus_history", "rf_history", "rf_filter_history", *captures.ARRAYS, *nearfield.ARRAYS)}
    meta = json.loads(str(arrays["metadata"]))
    meta["schema"], meta["solver"] = 2, "traveling-wave-normalized-3"
    meta["config"].pop("temporal_substeps")
    arrays["metadata"] = np.array(json.dumps(meta))
    np.savez(tmp_path/"old.npz", **arrays)
    restored = TravelingWaveSolver.load(tmp_path/"old.npz")
    assert restored.config.temporal_substeps == 1
    s.advance(101)
    restored.advance(101)
    np.testing.assert_array_equal(restored.plus, s.plus)


@pytest.mark.parametrize("value", [0, 65, True, 1.5])
def test_invalid_substeps_rejected(value):
    with pytest.raises(ValueError, match="temporal_substeps"):
        Configuration.from_dict({"temporal_substeps": value})


def test_nonlinear_pulse_converges_when_material_sections_are_refined(monkeypatch):
    from scripts.check_section_convergence import single_pass
    monkeypatch.setenv("DIODESIM_BACKEND", "c")
    try:
        reference, _ = single_pass(600, 1)
    except RuntimeError as exc:
        pytest.skip(str(exc))
    refined, _ = single_pass(300, 2)
    coarse, _ = single_pass(120, 5)
    fine_error = np.linalg.norm(refined-reference)/np.linalg.norm(reference)
    coarse_error = np.linalg.norm(coarse-reference)/np.linalg.norm(reference)
    assert fine_error < coarse_error < .02
