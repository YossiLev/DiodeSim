"""Peak-time diode maps, separation, simultaneous channels and continuation."""
import numpy as np
import pytest

from diodesim import captures
from diodesim.config import Configuration
from diodesim.solver import TravelingWaveSolver


def make(monkeypatch, backend="python"):
    monkeypatch.setenv("DIODESIM_BACKEND", backend)
    return TravelingWaveSolver(Configuration.from_dict({"nx":16, "nz":20, "arm_mode":"delay_only"}))


def test_three_separated_moments_capture_both_directions_and_carriers(monkeypatch):
    s = make(monkeypatch)
    n = s.config.roundtrip_steps
    peaks = {int(n*f): v for f,v in [(0.03,100),(.04,90),(.35,80),(.7,70),(.99,99)]}
    for step in range(n):
        score = peaks.get(step, 0)
        s.step_number = step
        s.plus[:] = np.sqrt(.75*score/s.plus.size)
        s.minus[:] = np.sqrt(.25*score/s.plus.size)
        s.carriers[:] = .2+.5*step/n
        captures.sample(s)
    s.step_number = n
    captures.finish(s)
    assert [e["total_intensity"] for e in s.capture_events] == pytest.approx([100,80,70])
    steps = [e["step"] for e in s.capture_events]
    for i,a in enumerate(steps):
        for b in steps[i+1:]:
            assert min(abs(a-b),n-abs(a-b))*s.config.dt_ps >= captures.SEPARATION_PS
    for i,event in enumerate(s.capture_events):
        maps = s.capture_completed_maps[i]
        assert maps[0].sum() == pytest.approx(.75*event["total_intensity"])
        assert maps[1].sum() == pytest.approx(.25*event["total_intensity"])
        assert maps[2,0,0] == pytest.approx(.2+.5*(event["step"]-1)/n)
    snap = s.snapshot()
    assert len(snap["diode_captures"]["events"]) == 3
    assert snap["diode_captures"]["events"][0]["maps"]["plus"] == s.capture_completed_maps[0,0].tolist()
    # Starting the next RT resets candidates but retains the published moments.
    before = s.capture_completed_maps.copy()
    captures.sample(s)
    np.testing.assert_array_equal(s.capture_completed_maps, before)
    assert s.capture_roundtrip == 1


@pytest.mark.parametrize("backend", ["python", "c"])
def test_partial_capture_checkpoint_replays_and_no_feedback(monkeypatch, tmp_path, backend):
    s = make(monkeypatch, backend)
    n = s.config.roundtrip_steps
    s.advance(n+75)
    s.save(tmp_path/"captures.npz")
    restored = TravelingWaveSolver.load(tmp_path/"captures.npz")
    for name in captures.ARRAYS:
        np.testing.assert_array_equal(getattr(restored,name), getattr(s,name))
    assert restored.capture_events == s.capture_events
    # The capture work has no RNG consumption and retains complete partial bins.
    s.advance(n-75)
    restored.advance(n-75)
    for name in (*captures.ARRAYS, "plus", "minus", "carriers"):
        np.testing.assert_array_equal(getattr(restored,name), getattr(s,name))
    assert restored.capture_events == s.capture_events


def test_dark_diode_has_no_invented_peak(monkeypatch):
    s = make(monkeypatch)
    s.plus.fill(0);s.minus.fill(0)
    captures.sample(s)
    s.step_number=s.config.roundtrip_steps
    captures.finish(s)
    assert s.capture_events == []


def test_old_mid_roundtrip_checkpoint_waits_for_complete_record(monkeypatch, tmp_path):
    s = make(monkeypatch)
    s.advance(75)
    path = tmp_path/"old.npz"
    s.save(path)
    with np.load(path, allow_pickle=False) as archive:
        arrays = {k: archive[k] for k in archive.files if k not in captures.ARRAYS}
    np.savez(path, **arrays)
    restored = TravelingWaveSolver.load(path)
    n = restored.config.roundtrip_steps
    restored.advance(n-75)
    assert restored.capture_events == []
    restored.advance(n)
    assert restored.capture_events
    assert restored.capture_roundtrip == 2
