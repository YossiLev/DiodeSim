"""Point traces sample simultaneous field and material states at every dt."""
import json

import numpy as np
import pytest

from diodesim import probes
from diodesim.config import Configuration
from diodesim.solver import TravelingWaveSolver


def make(monkeypatch, backend='python', **updates):
    monkeypatch.setenv('DIODESIM_BACKEND', backend)
    return TravelingWaveSolver(Configuration.from_dict(dict(nx=16, nz=20,
        arm_mode='delay_only', **updates)))


@pytest.mark.parametrize('orientation', ['absorber_left', 'absorber_right'])
def test_every_sample_both_backends_and_resume(monkeypatch, tmp_path, orientation):
    s = make(monkeypatch, orientation=orientation, temporal_substeps=2)
    c = make(monkeypatch, 'c', orientation=orientation, temporal_substeps=2)
    positions = [0, 80, -80]
    probes.initialize(s, positions)
    probes.initialize(c, positions)
    n = s.config.roundtrip_steps
    expected = np.zeros_like(s.probe_traces)
    x = s.probe_indices[:3]
    zb, zg, za = s.probe_indices[3:]
    assert s.gain_mask[zg] and not s.gain_mask[za]
    assert abs(s.z_mm[zb]-s.config.length_mm/2) <= s.config.length_mm/s.config.nz/2+1e-10
    for i in range(n+7):
        s.advance(1)
        expected[i % n] = np.column_stack((
            abs(s.plus[zb, x])**2+abs(s.minus[zb, x])**2,
            s.carriers[zg, x], s.carriers[za, x]))
    c.advance(n+7)
    np.testing.assert_array_equal(s.probe_traces, expected)
    np.testing.assert_allclose(c.probe_traces, expected, rtol=2e-6, atol=1e-14)
    assert probes.snapshot(s)['complete']
    assert probes.snapshot(s)['samples'] == n
    s.save(tmp_path/'trace.npz')
    r = TravelingWaveSolver.load(tmp_path/'trace.npz')
    np.testing.assert_array_equal(r.probe_traces, s.probe_traces)
    assert r.probe_x_um == positions
    s.advance(13); r.advance(13)
    np.testing.assert_array_equal(r.probe_traces, s.probe_traces)


def test_configure_and_legacy_checkpoint(monkeypatch, tmp_path):
    s = make(monkeypatch)
    s.advance(17)
    fields = s.plus.copy(), s.minus.copy(), s.carriers.copy()
    probes.initialize(s, [10, -20, 33])
    assert probes.snapshot(s)['samples'] == 0
    for invalid in ([1, 2], [0, 1, float('nan')], [0, 1, 900], ['0', 1, 2], [True, False, True]):
        with pytest.raises(ValueError):
            probes.initialize(s, invalid)
    for current, old in zip((s.plus, s.minus, s.carriers), fields):
        np.testing.assert_array_equal(current, old)
    s.save(tmp_path/'new.npz')
    with np.load(tmp_path/'new.npz', allow_pickle=False) as data:
        arrays = {name:data[name] for name in data.files if name != 'probe_traces'}
    metadata = json.loads(str(arrays['metadata']))
    metadata.pop('probes')
    arrays['metadata'] = np.array(json.dumps(metadata))
    np.savez(tmp_path/'old.npz', **arrays)
    old = TravelingWaveSolver.load(tmp_path/'old.npz')
    assert probes.snapshot(old)['samples'] == 0
    old.advance(1)
    assert probes.snapshot(old)['samples'] == 1


def test_display_reduction_preserves_extrema_and_time_order(monkeypatch):
    s = make(monkeypatch, temporal_substeps=4)
    n = s.config.roundtrip_steps
    s.step_number = n
    s.probe_traces[:, :, 1:] = .4
    for ch in range(3):
        s.probe_traces[123+ch, 0, ch] = 1 if ch else 20
        s.probe_traces[343+ch, 0, ch] = 0
    plot = probes.snapshot(s)['plots'][0]
    assert len(plot['x']) < n
    assert all(a < b for a, b in zip(plot['x'], plot['x'][1:]))
    assert max(plot['beam']) == 20
    for key in ('gain', 'absorber'):
        assert max(plot[key]) == 1 and min(plot[key]) == 0
