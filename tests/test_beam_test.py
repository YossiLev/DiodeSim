"""Deterministic isolated single-pulse propagation and shared-scale comparisons."""
import numpy as np
import pytest

from diodesim.beam_test import BeamTest, blocks
from diodesim.config import Configuration


def config(**updates):
    return Configuration.from_dict({'nx':32,'nz':20,'arm_mode':'delay_only',**updates})


@pytest.mark.parametrize('k',[1,2,4])
@pytest.mark.parametrize('direction',['left','right'])
def test_seed_energy_storage_and_lossless_steps(tmp_path,monkeypatch,k,direction):
    monkeypatch.setenv('DIODESIM_BACKEND','c')
    b=BeamTest(config(temporal_substeps=k),{'duration_ps':20,'energy_pj':23,'power_scale':.7,
        'position_mm':1,'direction':direction},tmp_path)
    try:
        first=b.snapshot()
        assert first['initial_energy_pj']==pytest.approx(23,rel=2e-14)
        np.testing.assert_allclose(first['initial']['y'],first['current']['y'],rtol=2e-14)
        assert sum(len(rows) for rows in blocks(b.solver))==b.solver.config.roundtrip_steps
        initial_n=b.solver.carriers.copy()
        for n in (1,7,93,b.solver.config.roundtrip_steps):
            b.solver.advance(n)
            result=b.snapshot()
            assert result['energy_ratio']==pytest.approx(1,rel=3e-13)
        np.testing.assert_allclose(b.solver.carriers,initial_n,atol=3e-15)
        assert np.max(b.solver.output_power)==0
    finally:b.close()


@pytest.mark.parametrize('order',[0,1,2,3])
def test_modes_positions_lineouts_do_not_mutate(tmp_path,monkeypatch,order):
    monkeypatch.setenv('DIODESIM_BACKEND','python')
    for pos in (-30,2.5,30):
        b=BeamTest(config(),{'duration_ps':20,'order':order,'position_mm':pos,'energy_pj':3},tmp_path)
        try:
            first=b.snapshot()
            before=[v.copy() for v in blocks(b.solver)]
            changed=b.snapshot(80,25,0)
            assert changed['step']==0 and changed['energy_pj']==first['energy_pj']
            unshifted=b.snapshot(80,0,0)
            np.testing.assert_allclose(np.array(changed['current']['x'])-unshifted['current']['x'],25)
            np.testing.assert_array_equal(changed['current']['y'],unshifted['current']['y'])
            for a,z in zip(blocks(b.solver),before):np.testing.assert_array_equal(a,z)
            assert b.initial.shape==(b.solver.config.roundtrip_steps,b.solver.config.nx)
        finally:b.close()


def test_active_material_switches_and_reference_immutable(tmp_path,monkeypatch):
    monkeypatch.setenv('DIODESIM_BACKEND','c')
    for key,pos,up in [('gain_enabled',2,True),('absorber_enabled',4.75,False)]:
        b=BeamTest(config(),{'duration_ps':20,'position_mm':pos,'energy_pj':.001,key:True},tmp_path)
        try:
            ref=b.initial.copy();n=b.solver.carriers.copy()
            b.solver.advance(20)
            out=b.snapshot()
            if up:
                assert out['energy_ratio']>1
                assert np.min(b.solver.carriers[b.solver.gain_mask]-n[b.solver.gain_mask])<0
            else:
                assert out['energy_ratio']<1
                assert np.max(b.solver.carriers[~b.solver.gain_mask])>0
            np.testing.assert_array_equal(b.initial,ref)
        finally:b.close()


def test_full_arm_zero_gdd_lossless_and_backends(tmp_path,monkeypatch):
    spec={'duration_ps':20,'position_mm':-30,'energy_pj':2}
    cfg=config(arm_mode='full',grating_gdd_ps2=0)
    monkeypatch.setenv('DIODESIM_BACKEND','python');a=BeamTest(cfg,spec,tmp_path)
    monkeypatch.setenv('DIODESIM_BACKEND','c');b=BeamTest(cfg,spec,tmp_path)
    try:
        a.solver.advance(113);b.solver.advance(113)
        np.testing.assert_allclose(a.solver.plus,b.solver.plus,rtol=2e-11,atol=1e-14)
        assert a.snapshot()['energy_ratio']==pytest.approx(1,rel=3e-13)
        assert b.snapshot()['energy_ratio']==pytest.approx(1,rel=3e-13)
    finally:a.close();b.close()


@pytest.mark.parametrize('spec',[{'energy_pj':-1},{'order':1.5},{'duration_ps':.0001},
                                  {'power_scale':0},{'position_mm':1e6},{'gain_enabled':1},
                                  {'direction':'bad'}])
def test_validation(tmp_path,spec):
    with pytest.raises(ValueError):BeamTest(config(),spec,tmp_path)


def test_test_switches_checkpoint_replay(tmp_path,monkeypatch):
    from diodesim.solver import TravelingWaveSolver
    monkeypatch.setenv('DIODESIM_BACKEND','c')
    b=BeamTest(config(),{'duration_ps':20,'gain_enabled':True},tmp_path)
    try:
        b.solver.advance(31)
        b.solver.save(tmp_path/'test.npz')
        r=TravelingWaveSolver.load(tmp_path/'test.npz')
        assert r.test_options==b.solver.test_options
        b.solver.advance(63);r.advance(63)
        np.testing.assert_array_equal(b.solver.plus,r.plus)
        np.testing.assert_array_equal(b.solver.carriers,r.carriers)
    finally:b.close()
