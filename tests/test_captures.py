"""Peak-time diode maps, separation, simultaneous channels and continuation."""
import numpy as np
import pytest

from diodesim import captures, nearfield
from diodesim.config import C_MM_PS, Configuration
from diodesim.solver import DelayArm, TravelingWaveSolver


def make(monkeypatch, backend="python", **updates):
    monkeypatch.setenv("DIODESIM_BACKEND", backend)
    return TravelingWaveSolver(Configuration.from_dict({"nx":16, "nz":20, "arm_mode":"delay_only", **updates}))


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
    for name in (*captures.ARRAYS, *nearfield.ARRAYS):
        np.testing.assert_array_equal(getattr(restored,name), getattr(s,name))
    assert restored.capture_events == s.capture_events
    # The capture work has no RNG consumption and retains complete partial bins.
    s.advance(n-75)
    restored.advance(n-75)
    for name in (*captures.ARRAYS, *nearfield.ARRAYS, "plus", "minus", "carriers"):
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
        arrays = {k: archive[k] for k in archive.files if k not in (*captures.ARRAYS, *nearfield.ARRAYS)}
    np.savez(path, **arrays)
    restored = TravelingWaveSolver.load(path)
    n = restored.config.roundtrip_steps
    restored.advance(n-75)
    assert restored.capture_events == []
    restored.advance(n)
    assert restored.capture_events
    assert restored.capture_roundtrip == 2


@pytest.mark.parametrize("substeps,stride", [(1, 1), (5, 1), (5, 3)])
def test_near_fields_use_earlier_outgoing_and_later_incoming_samples(monkeypatch, substeps, stride):
    s = make(monkeypatch, temporal_substeps=substeps)
    s.step_number = 101
    s.near_stride = stride
    channels = np.arange(1, 5)[:, None]
    times = np.arange(0, s.step_number, stride)[:, None, None]
    s.near_trace[:len(times)] = channels * times
    s.last_fields[2:6] = channels * (s.step_number-1)
    s.minus[0] = 2*s.step_number
    s.plus[-1] = 4*s.step_number
    for arm, scale in ((s.left, 1), (s.right, 3/np.sqrt(1-s.config.output_fraction))):
        arm.buffer[:] = scale*(s.step_number+np.arange(len(arm.buffer)))[:, None]

    for step in (70, s.step_number):
        maps = nearfield.reconstruct(s, step)
        half = s.config.near_cells
        distance = (np.arange(half)+.5)*s.config.length_mm/half
        transit = distance/(C_MM_PS*s.config.dt_ps)
        early, late = step-transit-substeps/2, step-1+transit+substeps/2
        expected = [(late[::-1], 4*early), (2*early[::-1], 3*late)]
        for result, (left, right) in zip(maps, expected):
            np.testing.assert_allclose(result[:, 0], np.r_[left, right]**2, rtol=1e-7)
            np.testing.assert_allclose(result, np.broadcast_to(result[:, :1], result.shape))
    state = s.snapshot()
    assert state["near_field"]["z_mm"][0] < 0
    assert state["near_field"]["z_mm"][-1] > s.config.length_mm
    assert len(state["maps"]["carriers"]) == s.config.nz


def test_pre_extension_capture_load_retains_chip_and_leaves_air_unavailable(monkeypatch, tmp_path):
    s = make(monkeypatch)
    s.advance_roundtrips()
    path = tmp_path/"captures.npz"
    s.save(path)
    with np.load(path, allow_pickle=False) as archive:
        arrays = {k: archive[k] for k in archive.files if k not in nearfield.ARRAYS}
    np.savez(path, **arrays)
    restored = TravelingWaveSolver.load(path)
    event = restored.snapshot()["diode_captures"]["events"][0]
    assert event["maps"]["plus"] == s.capture_completed_maps[0, 0].tolist()
    assert all(row is None for row in event["near_field"]["plus"])
    restored.advance_roundtrips()
    event = restored.snapshot()["diode_captures"]["events"][0]
    assert any(row is not None for row in event["near_field"]["plus"])


def test_arm_preview_matches_later_returns_across_a_cache_refill():
    kernel = np.array([.025j, -.1, .9, .1, -.025j])
    arm = DelayArm(19, 4, np.exp(.2j*np.arange(4)), kernel)
    rng = np.random.default_rng(21)
    for _ in range(27):
        arm.step(rng.normal(size=4) + 1j*rng.normal(size=4))
    indices = arm.index, arm.hindex, arm.cache_index
    buffer, history, cache = arm.buffer.copy(), arm.history.copy(), arm.cache.copy()
    preview = arm.preview(len(arm.buffer))
    assert (arm.index, arm.hindex, arm.cache_index) == indices
    for before, after in zip((buffer, history, cache), (arm.buffer, arm.history, arm.cache)):
        np.testing.assert_array_equal(before, after)
    actual = np.array([arm.step(np.zeros(4)) for _ in preview])
    np.testing.assert_allclose(preview, actual, atol=1e-14)
