"""Deterministic isolated single-pulse propagation and shared-scale comparisons."""
import numpy as np
import pytest

from diodesim.beam_test import BeamTest, blocks
from diodesim.config import Configuration, C_MM_PS


def config(**updates):
    return Configuration.from_dict({'nx':32,'nz':20,'arm_mode':'delay_only',**updates})


@pytest.mark.parametrize('backend',['python','c'])
@pytest.mark.parametrize('k',[1,5])
def test_physical_z_lineout_shows_opposing_air_motion(tmp_path,monkeypatch,backend,k):
    monkeypatch.setenv('DIODESIM_BACKEND',backend)
    cfg=config(nz=120,temporal_substeps=k)
    b=BeamTest(cfg,{'initial_state':'opposing','duration_ps':10,'position_mm':-5,
        'second_pulse':{'position_mm':10}},tmp_path)
    try:
        before=b.snapshot()['spatial']
        np.testing.assert_allclose(before['initial']['z_mm'],before['z_mm'])
        np.testing.assert_allclose(before['initial']['total'],before['total'],rtol=2e-14,atol=1e-18)
        def peak(profile,key):return profile['z_mm'][int(np.argmax(profile[key]))]
        tol=C_MM_PS*cfg.dt_ps*(k/2+1)
        assert peak(before,'rightward')==pytest.approx(-7.5,abs=tol)
        assert peak(before,'leftward')==pytest.approx(7.5,abs=tol)
        np.testing.assert_allclose(before['total'],np.array(before['rightward'])+before['leftward'],rtol=1e-15)
        assert before['half_range_mm']==20
        assert np.all(np.diff(before['z_mm'])>0)
        b.solver.advance(20)
        after=b.snapshot()['spatial']
        assert after['initial']==before['initial'],'Starting shapes remain at their original physical positions'
        assert peak(after,'rightward')-peak(before,'rightward')==pytest.approx(20*C_MM_PS*cfg.dt_ps,abs=1e-10)
        assert peak(after,'leftward')-peak(before,'leftward')==pytest.approx(-20*C_MM_PS*cfg.dt_ps,abs=1e-10)
        arrays=[a.copy() for a in blocks(b.solver)]
        shifted=b.snapshot(80,37,20,-50)['spatial']
        assert shifted==after,'Physical positions are independent of the temporal chart controls'
        wide=b.snapshot(spatial_x_um=80,spatial_half_range_mm=1e6)['spatial']
        assert len(wide['z_mm'])<=2000
        assert len(wide['initial']['z_mm'])<=2000
        assert wide['requested_x_um']==80
        assert wide['actual_x_um']==b.solver.x_um[np.argmin(abs(b.solver.x_um-80))]
        assert wide['z_mm'][0]==pytest.approx(wide['cavity_limits_mm'][0])
        assert wide['z_mm'][-1]==pytest.approx(wide['cavity_limits_mm'][1])
        assert b.solver.step_number==20
        for original,current in zip(arrays,blocks(b.solver)):
            np.testing.assert_array_equal(original,current)
    finally:b.close()


@pytest.mark.parametrize('orientation',['absorber_right','absorber_left'])
def test_physical_z_sections_and_total_density_scale(tmp_path,orientation):
    b=BeamTest(config(nz=40,temporal_substeps=5,orientation=orientation,power_density_scale=2.5),
               {'duration_ps':20},tmp_path)
    try:
        b.solver.plus.fill(2);b.solver.plus_history.fill(2)
        b.solver.minus.fill(3);b.solver.minus_history.fill(3)
        p=b.snapshot(spatial_half_range_mm=2)['spatial']
        assert p['z_mm'][0]==pytest.approx(-2)
        assert p['z_mm'][-1]==pytest.approx(2)
        np.testing.assert_allclose(p['rightward'],10)
        np.testing.assert_allclose(p['leftward'],22.5)
        np.testing.assert_allclose(p['total'],32.5)
        sections=p['diode_sections']
        assert sections[0]['start']==-2.5 and sections[1]['end']==2.5
        assert [s['section'] for s in sections]==(['gain','absorber'] if orientation=='absorber_right' else ['absorber','gain'])
        assert sections[0]['end']==(2 if orientation=='absorber_right' else -2)
    finally:b.close()


@pytest.mark.parametrize('settings',[{'spatial_half_range_mm':0},{'spatial_half_range_mm':-1},
    {'spatial_half_range_mm':float('nan')},{'spatial_half_range_mm':float('inf')},
    {'spatial_x_um':1e6},{'spatial_x_um':float('nan')}])
def test_physical_z_view_rejects_invalid_controls(tmp_path,settings):
    b=BeamTest(config(),{'duration_ps':20},tmp_path)
    try:
        with pytest.raises(ValueError):b.snapshot(**settings)
    finally:b.close()


@pytest.mark.parametrize('backend',['python','c'])
@pytest.mark.parametrize('k',[1,5])
def test_two_opposing_seeds_match_independent_pulses_and_conserve_energy(tmp_path,monkeypatch,backend,k):
    monkeypatch.setenv('DIODESIM_BACKEND',backend)
    cfg=config(temporal_substeps=k)
    first={'duration_ps':20,'width_um':50,'energy_pj':2,'position_mm':1,'order':0}
    second={'duration_ps':30,'width_um':75,'energy_pj':3,'position_mm':4,'order':1}
    spec={**first,'initial_state':'opposing','second_pulse':second}
    pair=BeamTest(cfg,spec,tmp_path)
    a=BeamTest(cfg,{**first,'direction':'right'},tmp_path)
    b=BeamTest(cfg,{**second,'direction':'left'},tmp_path)
    try:
        state=pair.snapshot(view_ps=0)
        assert state['initial_state']=='opposing'
        assert [p['direction'] for p in state['pulses']]==['right','left']
        assert [p['energy_pj'] for p in state['pulses']]==[2,3]
        assert state['initial_energy_pj']==pytest.approx(5,rel=3e-14)
        assert pair.center_ps==a.center_ps
        assert pair.pulses[1]['center_ps']==b.center_ps
        for name in ('plus','minus','plus_history','minus_history'):
            np.testing.assert_allclose(getattr(pair.solver,name),getattr(a.solver,name)+getattr(b.solver,name),rtol=2e-14,atol=1e-16)
        for side in ('left','right'):
            for name in ('buffer','history'):
                expected=getattr(getattr(a.solver,side),name)+getattr(getattr(b.solver,side),name)
                np.testing.assert_allclose(getattr(getattr(pair.solver,side),name),expected,rtol=2e-14,atol=1e-16)
        for bench in (pair,a,b):bench.solver.advance(137)
        for name in ('plus','minus','carriers'):
            if name!='carriers':
                np.testing.assert_allclose(getattr(pair.solver,name),getattr(a.solver,name)+getattr(b.solver,name),rtol=2e-12,atol=1e-14)
            else:np.testing.assert_array_equal(pair.solver.carriers,a.solver.carriers)
        assert pair.snapshot()['energy_ratio']==pytest.approx(1,rel=5e-13)
        assert spec['second_pulse']==second
        assert 'direction' not in second
    finally:pair.close();a.close();b.close()


@pytest.mark.parametrize('backend',['python','c'])
def test_opposing_pulses_bleach_shared_absorber_with_both_intensities(tmp_path,monkeypatch,backend):
    monkeypatch.setenv('DIODESIM_BACKEND',backend)
    cfg=config(nz=40,temporal_substeps=5)
    pair=BeamTest(cfg,{'initial_state':'opposing','duration_ps':10,'position_mm':4.75,
        'energy_pj':.1,'absorber_enabled':True,'second_pulse':{'energy_pj':.2,'position_mm':4.75}},tmp_path)
    try:
        s=pair.solver
        iz=int(np.argmin(abs(s.z_mm-4.75)));ix=int(np.argmin(abs(s.x_um)))
        # Put both pulse centers at the same physical absorber position.
        assert s.gain_mask[iz]==False
        intensity=abs(s.plus[iz,ix])**2+abs(s.minus[iz,ix])**2
        assert abs(s.plus[iz,ix])>0 and abs(s.minus[iz,ix])>0
        tau=cfg.recovery_times_ps[1]/(cfg.absorber_bias_v/4.8)**2
        rate=1/tau+intensity/cfg.absorber_saturation_ps
        expected=(intensity/cfg.absorber_saturation_ps)/rate*(1-np.exp(-rate*cfg.dt_ps))
        s.advance(1)
        assert s.carriers[iz,ix]==pytest.approx(expected,rel=2e-13,abs=1e-15)
    finally:pair.close()


@pytest.mark.parametrize('second',[[],{'energy_pj':-1},{'width_um':0},{'duration_ps':0},
    {'position_mm':1e8},{'order':1.5},{'direction':'right'}])
def test_opposing_second_pulse_validation(tmp_path,second):
    with pytest.raises(ValueError):
        BeamTest(config(),{'initial_state':'opposing','duration_ps':20,'second_pulse':second},tmp_path)


@pytest.mark.parametrize('orientation',['absorber_left','absorber_right'])
@pytest.mark.parametrize('k',[1,5])
def test_diode_chart_sections(tmp_path,orientation,k):
    b=BeamTest(config(orientation=orientation,temporal_substeps=k),{'duration_ps':20},tmp_path)
    try:
        s=b.snapshot()
        c=b.solver.config
        regions=s['diode_sections']
        forward=['absorber','gain'] if orientation=='absorber_left' else ['gain','absorber']
        assert [r['section'] for r in regions]==forward+forward[::-1]
        chip_ps=5*3.5/C_MM_PS
        assert chip_ps==pytest.approx(58.37371666)
        for pair,start,direction in ((regions[:2],0,'right'),
                (regions[2:],chip_ps+c.delay_steps[1]*c.dt_ps,'left')):
            assert pair[0]['start_ps']==pytest.approx(start)
            assert pair[0]['end_ps']==pair[1]['start_ps']
            assert pair[-1]['end_ps']-start==pytest.approx(chip_ps)
            for region in pair:
                assert region['direction']==direction
                length=getattr(c,region['section']+'_length_mm')
                assert region['end_ps']-region['start_ps']==pytest.approx(length*3.5/C_MM_PS)
        assert b.snapshot(20,37,0)['diode_sections']==regions
    finally:
        b.close()


@pytest.mark.parametrize('view',[100,0])
@pytest.mark.parametrize('plot_shift',[-70,25,5000])
def test_whole_picture_shift_is_display_only(tmp_path,view,plot_shift):
    b=BeamTest(config(temporal_substeps=5),{'duration_ps':20,'position_mm':1},tmp_path)
    try:
        b.solver.advance(7)
        arrays=[v.copy() for v in blocks(b.solver)]
        full=b.snapshot(view_ps=0)
        shown=b.snapshot(shift_ps=13,view_ps=view,plot_shift_ps=plot_shift)
        c=b.solver.config
        axis=(np.arange(c.roundtrip_steps)+.5)*c.dt_ps
        period=full['roundtrip_ps']
        ix=int(np.argmin(abs(b.solver.x_um)))
        values={'initial':np.asarray(b.initial[:,ix])*b.scale,
                'current':np.concatenate([abs(v[:,ix])**2*b.scale for v in arrays])}
        for name,extra in [('initial',0),('current',13)]:
            times=axis+extra+plot_shift
            if view:
                times=b.center_ps+(times-b.center_ps+period/2)%period-period/2
                chosen=np.flatnonzero(abs(times-b.center_ps)<=view/2)
            else:
                times=times%period
                chosen=np.arange(len(times))
            chosen=chosen[np.argsort(times[chosen])]
            # The full-cavity display is reduced to extrema-preserving samples.
            displayed=shown[name]
            selected=np.searchsorted(times[chosen],displayed['x'])
            np.testing.assert_allclose(displayed['x'],times[chosen][selected],atol=1e-12)
            np.testing.assert_allclose(displayed['y'],values[name][chosen][selected],rtol=1e-14)
        assert shown['plot_shift_ps']==plot_shift
        assert shown['plot_bounds_ps']==([b.center_ps-50,b.center_ps+50] if view else [0,period])
        assert shown['energy_pj']==full['energy_pj']
        assert shown['diode_sections']==full['diode_sections']
        assert shown['step']==7
        for before,after in zip(arrays,blocks(b.solver)):
            np.testing.assert_array_equal(before,after)
    finally:
        b.close()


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


@pytest.mark.parametrize('backend',['python','c'])
@pytest.mark.parametrize('enabled',[False,True])
def test_absorber_bypass_on_fine_grid(tmp_path,monkeypatch,backend,enabled):
    monkeypatch.setenv('DIODESIM_BACKEND',backend)
    b=BeamTest(config(nz=120,temporal_substeps=5),{
        'duration_ps':10,'position_mm':4.75,'energy_pj':.001,
        'absorber_enabled':enabled},tmp_path)
    try:
        before=b.solver.carriers.copy()
        b.solver.advance(120)
        result=b.snapshot()
        assert result['test_options']['absorber_enabled'] is enabled
        absorber=b.solver.carriers[~b.solver.gain_mask]
        if enabled:
            assert result['energy_ratio']<.9
            assert np.max(absorber)>0
        else:
            assert result['energy_ratio']==pytest.approx(1,abs=1e-12)
            np.testing.assert_array_equal(absorber,before[~b.solver.gain_mask])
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


@pytest.mark.parametrize('backend',['python','c'])
@pytest.mark.parametrize('temporal_filter',[False,True])
def test_arm_seed_does_not_invert_discarded_spatial_components(tmp_path,monkeypatch,backend,temporal_filter):
    # Reported apparatus: near-identity map with poorly conditioned edge modes.
    # A pseudoinverse used to seed ~10x excess raw energy, lost on diode entry.
    arm={'mirror_mm':350,'lenses':[
        {'type':'spherical','axis':'slow','position_mm':9.244,'focal_mm':9},
        {'type':'cylindrical','axis':'slow','position_mm':93.25,'focal_mm':75}]}
    cfg=config(nx=64,nz=120,temporal_substeps=5,orientation='absorber_left',
        arm_mode='full',temporal_filter_enabled=temporal_filter,
        optics_geometry={'version':1,'left':arm,'right':arm})
    monkeypatch.setenv('DIODESIM_BACKEND',backend)
    b=BeamTest(cfg,{'duration_ps':10,'position_mm':-5,'energy_pj':1},tmp_path)
    try:
        b.solver.advance(480)
        assert b.snapshot()['energy_ratio']==pytest.approx(1,abs=2e-6)
        np.testing.assert_array_equal(b.solver.carriers[~b.solver.gain_mask],0)
    finally:b.close()


@pytest.mark.parametrize('spec',[{'energy_pj':-1},{'order':1.5},{'duration_ps':.0001},
                                  {'power_scale':0},{'position_mm':1e6},{'gain_enabled':1},
                                  {'direction':'bad'}])
def test_validation(tmp_path,spec):
    with pytest.raises(ValueError):BeamTest(config(),spec,tmp_path)


@pytest.mark.parametrize('paired',[False,True])
def test_test_switches_checkpoint_replay(tmp_path,monkeypatch,paired):
    from diodesim.solver import TravelingWaveSolver
    monkeypatch.setenv('DIODESIM_BACKEND','c')
    spec={'duration_ps':20,'gain_enabled':True}
    if paired:spec.update(initial_state='opposing',second_pulse={'position_mm':4,'energy_pj':2})
    b=BeamTest(config(),spec,tmp_path)
    try:
        b.solver.advance(31)
        b.solver.save(tmp_path/'test.npz')
        r=TravelingWaveSolver.load(tmp_path/'test.npz')
        assert r.test_options==b.solver.test_options
        b.solver.advance(63);r.advance(63)
        np.testing.assert_array_equal(b.solver.plus,r.plus)
        np.testing.assert_array_equal(b.solver.carriers,r.carriers)
    finally:b.close()
