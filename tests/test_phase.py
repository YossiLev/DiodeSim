"""Wrapped envelope phases remain synchronized with intensities and checkpoints."""
import numpy as np
import pytest

from diodesim import captures, nearfield
from diodesim.config import Configuration
from diodesim.solver import TravelingWaveSolver


def make(monkeypatch,backend="python"):
    monkeypatch.setenv("DIODESIM_BACKEND",backend)
    return TravelingWaveSolver(Configuration.from_dict({"nx":16,"nz":20,"arm_mode":"delay_only"}))


def check_phase(actual,expected):
    np.testing.assert_allclose(np.exp(1j*np.asarray(actual)),np.exp(1j*np.asarray(expected)),atol=6e-7)


def test_current_phase_retains_wavefront_and_global_phase(monkeypatch):
    s=make(monkeypatch)
    theta=np.arange(s.plus.size).reshape(s.plus.shape)*.37-8
    s.plus[:]=np.exp(1j*theta)
    s.minus[:]=2*np.exp(-1j*theta+.6j)
    snap=s.snapshot()
    check_phase(snap["phases"]["plus"],theta)
    check_phase(snap["phases"]["minus"],-theta+.6)
    assert np.asarray(snap["phases"]["plus"]).min()>=0
    assert np.asarray(snap["phases"]["plus"]).max()<2*np.pi
    s.plus*=np.exp(.7j)
    check_phase(s.snapshot()["phases"]["plus"],theta+.7)


@pytest.mark.parametrize("backend",["python","c"])
def test_peak_phases_near_phases_and_checkpoint(monkeypatch,tmp_path,backend):
    s=make(monkeypatch,backend)
    n=s.config.roundtrip_steps
    s.advance(n+79)
    for event,fields in zip(s.snapshot()["diode_captures"]["events"],s.capture_completed_fields):
        for i,key in enumerate(("plus","minus")):
            check_phase(event["phases"][key],np.angle(fields[i]))
            np.testing.assert_allclose(abs(fields[i])**2,event["maps"][key],rtol=4e-7,atol=1e-20)
    s.save(tmp_path/"phase.npz")
    r=TravelingWaveSolver.load(tmp_path/"phase.npz")
    for name in (*captures.ARRAYS,*nearfield.ARRAYS):
        np.testing.assert_array_equal(getattr(r,name),getattr(s,name))
    s.advance(n-79);r.advance(n-79)
    np.testing.assert_array_equal(s.capture_completed_fields,r.capture_completed_fields)
    snap=s.snapshot()
    for rank,event in enumerate(snap["diode_captures"]["events"]):
        for i,key in enumerate(("plus","minus")):
            rows=event["near_field"]["phases"][key]
            for z,row in enumerate(rows):
                field=s.near_completed_fields[rank,i,z]
                if np.isfinite(field).all():check_phase(row,np.angle(field))
                else:assert row is None


def test_old_intensity_captures_have_no_invented_phase(monkeypatch,tmp_path):
    s=make(monkeypatch);s.advance_roundtrips()
    s.save(tmp_path/"current.npz")
    with np.load(tmp_path/"current.npz",allow_pickle=False) as archive:
        arrays={name:archive[name] for name in archive.files if name not in (*captures.FIELD_ARRAYS,"near_completed_fields")}
    np.savez(tmp_path/"old.npz",**arrays)
    r=TravelingWaveSolver.load(tmp_path/"old.npz")
    snap=r.snapshot()
    assert snap["diode_captures"]["events"][0]["phases"] is None
    assert snap["phases"]["plus"] is not None
    r.advance_roundtrips()
    assert r.snapshot()["diode_captures"]["events"][0]["phases"] is not None


def test_native_phase_captures_match_reference(monkeypatch):
    a=make(monkeypatch,"python");b=make(monkeypatch,"c")
    a.advance_roundtrips();b.advance_roundtrips()
    np.testing.assert_allclose(a.capture_completed_fields,b.capture_completed_fields,rtol=4e-6,atol=1e-12)
    np.testing.assert_allclose(a.near_completed_fields,b.near_completed_fields,rtol=4e-6,atol=1e-12,equal_nan=True)
