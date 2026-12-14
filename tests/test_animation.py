"""Movies retain every dt without advancing or perturbing the live solver."""
import numpy as np
import pytest

from diodesim.animation import Recording, FrameSink, frame_budget
from diodesim import nearfield
from diodesim.config import Configuration
from diodesim.solver import TravelingWaveSolver


def config(**updates):
    return Configuration.from_dict({"nx":16,"nz":20,"arm_mode":"delay_only", **updates})


@pytest.mark.parametrize("backend",["python","c"])
def test_replayed_windows_match_every_original_step_and_keep_live_state(monkeypatch, backend):
    monkeypatch.setenv("DIODESIM_BACKEND",backend)
    s = TravelingWaveSolver(config(temporal_substeps=2))
    movie = Recording(s)
    try:
        movie.seed(s)
        # Deliberate edge and middle centers, to exercise clipping at both ends.
        n = s.config.roundtrip_steps
        centers = [1, n//2, n]
        halo = int(np.floor(50/s.config.dt_ps))
        expected = {0:np.array([abs(s.plus)**2,abs(s.minus)**2,s.carriers],np.float32)}
        phases = {0:np.angle([s.plus,s.minus])}
        while s.step_number < n:
            s.advance(min(64,n-s.step_number)) if not any(abs(s.step_number+1-x)<=halo+64 for x in centers) else s.advance(1)
            if any(abs(s.step_number-x)<=halo for x in centers):
                expected[s.step_number] = np.array([abs(s.plus)**2, abs(s.minus)**2, s.carriers],np.float32)
                phases[s.step_number] = np.angle([s.plus,s.minus])
        before = [s.plus.copy(),s.minus.copy(),s.carriers.copy(),s.output.copy()]
        rng = s.rng_plus.bit_generator.state
        movie.build([{"step":x,"total_intensity":1} for x in centers])
        assert movie.meta["status"] == "ready"
        assert movie.meta["clips"][0]["start_step"] == 0
        assert movie.meta["clips"][-1]["last_offset_ps"] == 0
        for rank, clip in enumerate(movie.meta["clips"]):
            assert clip["frames"] == min(n,centers[rank]+halo)-max(0,centers[rank]-halo)+1
            for i in range(clip["frames"]):
                data = np.frombuffer(movie.frame(movie.id,rank,i),dtype="<f4")
                actual = data[:3*20*16].reshape(3,20,16)
                air = data[3*20*16:3*20*16+2*40*16].reshape(2,40,16)
                np.testing.assert_allclose(air,nearfield.reconstruct(s,clip["start_step"]+i),rtol=2e-6,atol=1e-18,equal_nan=True)
                np.testing.assert_allclose(actual,expected[clip["start_step"]+i],atol=1e-20,rtol=2e-6)
                phase_offset=3*20*16+2*40*16
                phase=data[phase_offset:phase_offset+2*20*16].reshape(2,20,16)
                np.testing.assert_allclose(np.exp(1j*phase),np.exp(1j*phases[clip["start_step"]+i]),atol=6e-7)
                air_phase=data[phase_offset+2*20*16:].reshape(2,40,16)
                fields=nearfield.reconstruct(s,clip["start_step"]+i,complex_fields=True)
                np.testing.assert_allclose(np.exp(1j*air_phase),np.exp(1j*np.angle(fields)),atol=6e-7,equal_nan=True)
        assert s.step_number == n
        assert s.rng_plus.bit_generator.state == rng
        for array, original in zip((s.plus,s.minus,s.carriers,s.output),before):
            np.testing.assert_array_equal(array,original)
        for args in [("bad",0,0),(movie.id,-1,0),(movie.id,0,100000),(movie.id,True,0)]:
            with pytest.raises(ValueError):movie.frame(*args)
        assert movie.meta["near_field"]["z_mm"][0] < 0
        assert movie.meta["near_field"]["z_mm"][-1] > s.config.length_mm
        assert not movie.seed_path.exists()
    finally:
        directory=movie.directory
        movie.close()
        assert not directory.exists()


@pytest.mark.parametrize("backend",["python","c"])
def test_optional_sink_does_not_change_trajectory(monkeypatch, tmp_path, backend):
    monkeypatch.setenv("DIODESIM_BACKEND",backend)
    c=config()
    a,b=TravelingWaveSolver(c),TravelingWaveSolver(c)
    sink=FrameSink(tmp_path/"frames.bin",c,[(1,10),(64,70)])
    try:
        a._animation_sink=sink
        a.advance(100);b.advance(100)
        for field in ("plus","minus","carriers","output"):
            np.testing.assert_array_equal(getattr(a,field),getattr(b,field))
        assert np.max(sink.frames[:,:2]) > 0
    finally:sink.close()


def test_memory_budget_and_empty_recording(monkeypatch):
    monkeypatch.setenv("DIODESIM_BACKEND","python")
    with pytest.raises(ValueError,match="8 GB"):
        # Large but otherwise valid state: Nx high, temporal dt independently refined.
        frame_budget(Configuration(nx=256,nz=1200,temporal_substeps=1))
    s=TravelingWaveSolver(config())
    movie=Recording(s)
    try:
        movie.seed(s);movie.build([])
        assert movie.meta["status"] == "empty"
        assert not movie.path.exists()
    finally:movie.close()


@pytest.mark.parametrize("arm_mode",["full","delay_only"])
def test_air_matches_snapshot_with_incoming_preview_and_lens_mask(monkeypatch, arm_mode):
    monkeypatch.setenv("DIODESIM_BACKEND","c")
    geometry={"version":1,**{side:{"mirror_mm":350,"lenses":[
        {"type":"spherical","axis":"slow","position_mm":2,"focal_mm":8},
        {"type":"cylindrical","axis":"slow","position_mm":108,"focal_mm":100}]}
        for side in ("left","right")}}
    s=TravelingWaveSolver(config(arm_mode=arm_mode,optics_geometry=geometry))
    movie=Recording(s)
    try:
        movie.seed(s)
        s.advance(s.config.roundtrip_steps)
        center=s.config.roundtrip_steps//2
        movie.build([{"step":center,"total_intensity":1}])
        c=movie.meta["clips"][0]
        # The replay stops at window end; incoming air samples beyond that
        # time come from already-determined returns, not an advanced live state.
        for i in (0,c["peak_frame"],c["frames"]-1):
            air=movie.near_frames[i]
            expected=nearfield.reconstruct(s,c["start_step"]+i)
            np.testing.assert_allclose(air,expected,rtol=2e-6,atol=1e-18,equal_nan=True)
            assert np.isnan(air).any()  # beyond the first lens stays unavailable
            assert np.isfinite(air).any()
        peak=movie.frame(movie.id,0,c["peak_frame"])
        assert len(peak)==(5*s.config.nz+8*s.config.near_cells)*s.config.nx*4
    finally:movie.close()
