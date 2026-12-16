"""Fourier screens use complex mirror fields and average intensity over an RT."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from diodesim import mirror_screen
from diodesim.arm_optics import ABCDOperator
from diodesim.config import Configuration
from diodesim.solver import TravelingWaveSolver


def test_fourier_lens_law_and_phase_sensitivity():
    n, wavelength, f = 128, 1064e-9, .1
    x = (np.arange(n)+.5-n/2)*2e-3/n
    s = SimpleNamespace(config=SimpleNamespace(nx=n, wavelength_nm=1064, roundtrip_steps=2),
                        step_number=0, channel_x=np.array([x, x]))
    mirror_screen.initialize(s)
    field = np.exp(-(x/.2e-3)**2)
    tilted = field*np.exp(2j*np.pi*8*x/(2e-3))
    np.testing.assert_allclose(abs(field), abs(tilted), atol=1e-15)
    # Opposite optical signs across time must add intensities, not cancel.
    spectra = np.fft.fft(np.array([field, tilted]), axis=1)
    mirror_screen.sample(s, spectra)
    mirror_screen.sample(s, -spectra)
    mirror_screen.finish(s)
    s.step_number = 2
    for side, source in enumerate((field, tilted)):
        profile = mirror_screen.payload(s, side)
        xs = np.array(profile['x'])*1e-6
        matrix = np.array([[0, f], [-1/f, 0]])
        screen = ABCDOperator(matrix, x, xs, wavelength).apply(source)
        expected = abs(screen)**2
        np.testing.assert_allclose(profile['y'], expected/expected.max(), atol=2e-13)
    left, right = (mirror_screen.payload(s, side) for side in (0, 1))
    assert left['x'][np.argmax(left['y'])] == pytest.approx(0)
    assert right['x'][np.argmax(right['y'])] == pytest.approx(f*wavelength*8/2e-3*1e6)
    width = np.sqrt(np.average((np.array(left['x'])*1e-6)**2, weights=left['y']))
    assert width == pytest.approx(f*wavelength/(2*np.pi*.2e-3), rel=1e-8)


@pytest.mark.parametrize('linked', [False, True])
def test_both_engines_and_checkpoint(monkeypatch, tmp_path, linked):
    config = dict(nx=16, nz=20, temporal_filter_enabled=False)
    if linked:
        config['optics_geometry'] = {'version':1, **{side:{'mirror_mm':distance, 'lenses':[
            {'position_mm':8,'focal_mm':8,'type':'spherical','axis':'slow'},
            {'position_mm':108,'focal_mm':100,'type':'cylindrical','axis':'slow'}]}
            for side, distance in [('left',350),('right',400)]}}
    monkeypatch.setenv('DIODESIM_BACKEND', 'python')
    s = TravelingWaveSolver(Configuration.from_dict(config))
    monkeypatch.setenv('DIODESIM_BACKEND', 'c')
    c = TravelingWaveSolver(Configuration.from_dict(config))
    n = s.config.roundtrip_steps
    expected = np.zeros((2, s.config.nx))
    for _ in range(n):
        s.advance(1)
        expected += abs(np.fft.fft(s.last_fields[:2], axis=1))**2/s.config.nx/n
    c.advance(n)
    np.testing.assert_allclose(s.mirror_screen_profiles, expected, rtol=3e-14, atol=1e-25)
    np.testing.assert_allclose(c.mirror_screen_profiles, expected, rtol=3e-12, atol=1e-25)
    snap = c.snapshot()
    for side, key in enumerate(('left_mirror','right_mirror')):
        screen = snap['channels'][key]['fourier_screen']
        dx = c.channel_x[side,1]-c.channel_x[side,0]
        assert screen['x'][1]-screen['x'][0] == pytest.approx(.1*1064e-9/(c.config.nx*dx)*1e6)
        assert screen['complete'] and max(screen['y']) == pytest.approx(1)
    c.advance(23)
    c.save(tmp_path/'screen.npz')
    restored = TravelingWaveSolver.load(tmp_path/'screen.npz')
    c.advance(n-23); restored.advance(n-23)
    for name in mirror_screen.ARRAYS:
        np.testing.assert_array_equal(getattr(c,name),getattr(restored,name))


def test_legacy_record_waits_for_full_rt(monkeypatch, tmp_path):
    monkeypatch.setenv('DIODESIM_BACKEND', 'c')
    s = TravelingWaveSolver(Configuration.from_dict({'nx':16,'nz':20,'arm_mode':'delay_only'}))
    n = s.config.roundtrip_steps
    s.advance(n+23)
    s.save(tmp_path/'current.npz')
    with np.load(tmp_path/'current.npz', allow_pickle=False) as data:
        arrays = {key:data[key] for key in data.files if key not in mirror_screen.ARRAYS}
    meta = json.loads(str(arrays['metadata']))
    meta.pop('mirror_screen_start_step')
    arrays['metadata'] = np.array(json.dumps(meta))
    np.savez(tmp_path/'old.npz', **arrays)
    r = TravelingWaveSolver.load(tmp_path/'old.npz')
    assert not mirror_screen.payload(r,0)['available']
    r.advance(n-23)
    assert not mirror_screen.payload(r,0)['available']
    r.advance(n)
    assert mirror_screen.payload(r,0)['complete']
