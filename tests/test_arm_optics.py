"""Geometry drives timing and full sampled fields, including mirror-plane maps."""
import json
import subprocess

import numpy as np
import pytest

from diodesim.arm_optics import ABCDOperator, matrices, mirror_grid
from diodesim.config import Configuration, C_MM_PS
from diodesim.solver import TravelingWaveSolver


def geometry(left=350, right=350):
    return {"version":1, **{s:{"mirror_mm":d,"lenses":[
        {"position_mm":8,"focal_mm":8,"type":"spherical","axis":"slow"},
        {"position_mm":108,"focal_mm":100,"type":"cylindrical","axis":"slow"}]}
        for s,d in [("left",left),("right",right)]}}


def test_python_matrices_match_browser():
    raw=subprocess.check_output(["node","-e",'const M=require("./diodesim/web/optics-model.js");const c=M.defaults();console.log(JSON.stringify([M.calculate(c).left.slow.oneWayMatrix,M.calculate(c).left.slow.matrix]));'],text=True)
    one, full = matrices(geometry(), "left")
    browser=np.asarray(json.loads(raw)).reshape(2,2,2)
    np.testing.assert_allclose(one, browser[0]*[[1,.001],[1000,1]], atol=1e-12)
    np.testing.assert_allclose(full, browser[1]*[[1,.001],[1000,1]], atol=1e-12)


def test_mirrors_not_frequency_or_collision_set_delays():
    c=Configuration.from_dict({"optics_geometry":geometry(360,400)})
    assert c.delay_steps == tuple(round(2*d/C_MM_PS/c.dt_ps) for d in (360,400))
    assert c.roundtrip_steps == sum(c.delay_steps)+2*c.nz*c.temporal_substeps
    assert c.changed(fundamental_mhz=999,collision_mm=-10).delay_steps == c.delay_steps
    ideal=2*(360+400+c.group_index*c.length_mm)/C_MM_PS
    assert c.derived()["geometry_fundamental_mhz"] == pytest.approx(1e6/ideal)
    assert abs(c.roundtrip_steps*c.dt_ps-ideal) <= c.dt_ps
    assert c.changed(optics_geometry=geometry(361,400)).delay_steps[0] != c.delay_steps[0]
    changed=geometry(360,400);changed["left"]["lenses"][0]["focal_mm"]=9
    assert c.changed(optics_geometry=changed).delay_steps == c.delay_steps


@pytest.mark.parametrize("nx",[32,64,128])
@pytest.mark.parametrize("path",["one","full"])
def test_complex_gaussian_agrees_with_q_law(nx,path):
    wl=1064e-9;x=(np.arange(nx)+.5-nx/2)*450e-6/nx;w0=60e-6
    one, full=matrices(geometry(),"left");m=one if path=="one" else full
    xo=mirror_grid(one,x,wl) if path=="one" else x
    op=ABCDOperator(m,x,xo,wl);field=np.exp(-(x/w0)**2);out=op.apply(field)
    q0=1j*np.pi*w0*w0/wl;q=(m[0,0]*q0+m[0,1])/(m[1,0]*q0+m[1,1])
    w=np.sqrt(wl/np.pi*abs(q)**2/q.imag)
    expected=np.sqrt(w0/w)*np.exp(-(xo/w)**2)*np.exp(1j*np.pi/wl*q.real/abs(q)**2*xo**2)
    phase=np.vdot(expected,out)/abs(np.vdot(expected,out))
    np.testing.assert_allclose(out,phase*expected,atol=2e-6,rtol=1e-5)
    assert (abs(out)**2).sum()*(xo[1]-xo[0]) == pytest.approx((abs(field)**2).sum()*(x[1]-x[0]),rel=1e-6)


def test_imaging_parity_and_fourier_case():
    n=64;x=(np.arange(n)+.5-n/2)*450e-6/n;wl=1064e-9
    e=np.exp(-((x-30e-6)/40e-6)**2)*(1+.1j)
    mirror=ABCDOperator([[-1,0],[0,-1]],x,x,wl)
    np.testing.assert_allclose(abs(mirror.apply(e)),abs(e[::-1]),atol=1e-13)
    f=.01;xo=mirror_grid(np.array([[0,f],[-1/f,0]]),x,wl)
    op=ABCDOperator([[0,f],[-1/f,0]],x,xo,wl)
    out=op.apply(np.exp(-(x/40e-6)**2))
    width=wl*f/(np.pi*40e-6)
    np.testing.assert_allclose(abs(out)/max(abs(out)),np.exp(-(xo/width)**2)/max(np.exp(-(xo/width)**2)),atol=1e-6)


@pytest.mark.parametrize("backend",["python","c"])
def test_geometry_trajectory_and_checkpoint(monkeypatch,tmp_path,backend):
    monkeypatch.setenv("DIODESIM_BACKEND",backend)
    c=Configuration.from_dict({"nx":16,"nz":20,"optics_geometry":geometry(350,360),"temporal_substeps":2,"temporal_filter_enabled":False})
    s=TravelingWaveSolver(c);s.advance(c.roundtrip_steps+79)
    assert np.ptp(s.channel_x[0]) > np.ptp(s.x_um*1e-6)
    snap=s.snapshot();assert snap["optical_arm_maps_si"]
    assert max(snap["channels"]["left_mirror"]["x"]) > max(snap["channels"]["left_out"]["x"])
    s.save(tmp_path/"geometry.npz");r=TravelingWaveSolver.load(tmp_path/"geometry.npz")
    s.advance(127);r.advance(127)
    for name in ("plus","minus","output","profiles","moments"):
        np.testing.assert_array_equal(getattr(s,name),getattr(r,name))
    assert r.config.optics_geometry == c.optics_geometry


def test_geometry_native_matches_reference(monkeypatch):
    c=Configuration.from_dict({"nx":32,"nz":20,"optics_geometry":geometry(350,360),"temporal_filter_enabled":True})
    monkeypatch.setenv("DIODESIM_BACKEND","python");a=TravelingWaveSolver(c)
    monkeypatch.setenv("DIODESIM_BACKEND","c");b=TravelingWaveSolver(c)
    a.advance(c.roundtrip_steps+23);b.advance(c.roundtrip_steps+23)
    for name in ("plus","minus","carriers","output","profiles","moments","last_fields"):
        np.testing.assert_allclose(getattr(a,name),getattr(b,name),rtol=3e-10,atol=1e-13,err_msg=name)


def test_spatial_operator_does_not_force_a_gaussian_or_renormalize():
    x=(np.arange(64)+.5-32)*450e-6/64
    one,full=matrices(geometry(),"left");op=ABCDOperator(full,x,x,1064e-9)
    a=np.exp(-((x-40e-6)/30e-6)**2);b=np.exp(-((x+60e-6)/20e-6)**2)*1j
    np.testing.assert_allclose(op.apply(a+b),op.apply(a)+op.apply(b),atol=1e-13)
    np.testing.assert_allclose(op.apply(3*a),3*op.apply(a),atol=1e-13)


@pytest.mark.parametrize("k", [1, 2, 5])
def test_geometry_impulse_returns_after_exact_reported_roundtrip(monkeypatch, k):
    monkeypatch.setenv("DIODESIM_BACKEND", "c")
    c = Configuration.from_dict({"nx":16, "nz":20, "temporal_substeps":k,
        "optics_geometry":geometry(360,400), "arm_mode":"delay_only", "stripe_width_um":450,
        "noise_amplitude":0, "output_fraction":0, "gain_coefficient_mm":0,
        "absorption_coefficient_mm":0, "internal_loss_mm":0})
    s = TravelingWaveSolver(c)
    s.edge[:] = 1
    s.diffract[:] = 1
    s.plus[0] = 1
    if k > 1:
        s.plus_history[-1, 0] = 1
    s.advance(c.roundtrip_steps-1)
    np.testing.assert_allclose(s.plus[0], 0, atol=1e-14)
    s.advance(1)
    np.testing.assert_allclose(s.plus[0], 1, atol=1e-14)


def test_old_checkpoint_without_geometry_fields_remains_legacy(monkeypatch, tmp_path):
    monkeypatch.setenv("DIODESIM_BACKEND", "python")
    s = TravelingWaveSolver(Configuration.from_dict({"nx":16,"nz":20}))
    s.advance(37)
    s.save(tmp_path/"current.npz")
    with np.load(tmp_path/"current.npz", allow_pickle=False) as archive:
        arrays = {k: archive[k] for k in archive.files}
    meta = json.loads(str(arrays["metadata"]))
    for key in ("optics_geometry", "temporal_filter_enabled"):
        meta["config"].pop(key)
    arrays["metadata"] = np.array(json.dumps(meta))
    np.savez(tmp_path/"old.npz", **arrays)
    restored = TravelingWaveSolver.load(tmp_path/"old.npz")
    assert restored.config.optics_geometry is None
    assert restored.config.roundtrip_steps == s.config.roundtrip_steps
    restored.advance(67); s.advance(67)
    np.testing.assert_array_equal(restored.plus, s.plus)
