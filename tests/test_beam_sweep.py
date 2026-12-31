"""Fresh deterministic single pulses, exact step targets and small sweep results."""
import pytest
from diodesim.beam_sweep import PulseSweep, pulse_fwhm_ps, resolved_pulse_peaks, separate_final_pulses
from diodesim.beam_test import BeamTest
from diodesim.config import Configuration
from diodesim.server import pulse_sweep_plan


def plan(**updates):
    return pulse_sweep_plan({'config':{'nx':16,'nz':20,'arm_mode':'delay_only'},
        'pulse':{'duration_ps':20,'position_mm':4.75,'energy_pj':.001,'absorber_enabled':True},
        'parameter':'absorber_bias_v','start':3,'stop':6,'step':1.5,'steps':23,**updates})


def metric_example(centers=None,energies=(2,5)):
    import numpy as np
    from types import SimpleNamespace
    from diodesim.beam_test import cavity_sample_direction
    c=Configuration.from_dict({'nx':16,'nz':20,'arm_mode':'delay_only'})
    n=c.roundtrip_steps
    solver=SimpleNamespace(config=c,step_number=0,
        right=SimpleNamespace(buffer=np.empty((c.delay_steps[1],0)),kernel=np.ones(1)))
    centers=centers or (n//4,3*n//4)
    # Pulse 1 is rightward, pulse 2 leftward, regardless of physical position.
    centers=sorted(centers,key=lambda index:cavity_sample_direction(solver,index)!='right')
    power=np.zeros(n)
    for center,energy,width in zip(centers,energies,(14,20)):
        offset=(np.arange(n)-center+n//2)%n-n//2
        pulse=np.exp(-4*np.log(2)*(offset/width)**2)
        power+=pulse*energy/(pulse.sum()*c.dt_ps)
    initial=[{'position_mm':-5,'energy_pj':1,'center_ps':(centers[0]+.5)*c.dt_ps},
             {'position_mm':10,'energy_pj':4,'center_ps':(centers[1]+.5)*c.dt_ps}]
    return solver,initial,power,centers


@pytest.mark.parametrize('seam',[False,True])
def test_separate_pulse_energy_widths_and_direction_matching(seam):
    c=Configuration.from_dict({'nx':16,'nz':20,'arm_mode':'delay_only'})
    centers=(0,c.roundtrip_steps//2) if seam else None
    s,initial,power,_=metric_example(centers)
    result=separate_final_pulses(power,power*.3,s,initial)
    assert result['status']=='resolved' and result['count']==2
    a,b=result['pulses']
    assert a['direction']=='right' and b['direction']=='left'
    assert a['energy_pj']==pytest.approx(2)
    assert b['energy_pj']==pytest.approx(5)
    assert a['energy_ratio']==pytest.approx(2)
    assert b['energy_ratio']==pytest.approx(1.25)
    assert a['fwhm_ps']==pytest.approx(14*s.config.dt_ps,rel=1e-13)
    assert b['fwhm_ps']==pytest.approx(20*s.config.dt_ps,rel=1e-13)
    assert a['energy_pj']+b['energy_pj']==pytest.approx(power.sum()*s.config.dt_ps)


@pytest.mark.parametrize('survivor',[0,1])
def test_separate_metrics_leave_missing_pulse_null(survivor):
    energies=[0,0];energies[survivor]=3
    s,initial,power,_=metric_example(energies=energies)
    result=separate_final_pulses(power,power,s,initial)
    assert result['status']=='one_pulse' and result['count']==1
    assert result['pulses'][1-survivor] is None
    assert result['pulses'][survivor]['energy_pj']==pytest.approx(3)
    assert result['pulses'][survivor]['energy_ratio']==pytest.approx(3/initial[survivor]['energy_pj'])


def test_separate_metrics_allow_missing_fwhm_at_lateral_node():
    import numpy as np
    s,initial,power,_=metric_example()
    result=separate_final_pulses(power,np.zeros_like(power),s,initial)
    assert all(p['energy_pj']>0 and p['fwhm_ps'] is None for p in result['pulses'])


def test_separate_metrics_ignore_initial_position_order():
    s,initial,power,_=metric_example()
    initial[0]['position_mm'],initial[1]['position_mm']=10,-5
    result=separate_final_pulses(power,power,s,initial)
    assert result['pulses'][0]['energy_pj']==pytest.approx(2)
    assert result['pulses'][1]['energy_pj']==pytest.approx(5)


def test_separate_metrics_distinguish_directions_at_same_position():
    c=Configuration.from_dict({'nx':16,'nz':20,'arm_mode':'delay_only'})
    count=c.nz
    a=100
    centers=(count+a,count+c.delay_steps[1]-1-a)
    s,initial,power,_=metric_example(centers)
    result=separate_final_pulses(power,power,s,initial)
    assert result['count']==2 and result['status']=='resolved'
    assert result['pulses'][0]['z_mm']==pytest.approx(result['pulses'][1]['z_mm'])
    assert all(p is not None for p in result['pulses'])


def test_separate_metrics_leave_two_pulses_in_same_direction_ambiguous():
    c=Configuration.from_dict({'nx':16,'nz':20,'arm_mode':'delay_only'})
    s,initial,power,_=metric_example((c.nz+100,c.nz+200))
    result=separate_final_pulses(power,power,s,initial)
    assert result['status']=='ambiguous' and result['pulses']==[None,None]


def test_separate_metrics_retain_a_weak_resolved_pulse():
    s,initial,power,_=metric_example(energies=(2,1e-6))
    result=separate_final_pulses(power,power,s,initial)
    assert result['status']=='resolved'
    assert result['pulses'][1]['energy_pj']==pytest.approx(1e-6,rel=1e-10)


def test_separate_energies_partition_all_samples_including_background():
    s,initial,power,_=metric_example()
    power+=1e-6
    result=separate_final_pulses(power,power,s,initial)
    assert result['status']=='resolved'
    assert sum(p['energy_pj'] for p in result['pulses'])==pytest.approx(power.sum()*s.config.dt_ps,rel=1e-14)


def test_separate_measurements_ignore_display_window_and_energy_ignores_lineout_x(tmp_path):
    from diodesim.beam_sweep import final_observation
    b=BeamTest(Configuration.from_dict({'nx':16,'nz':20,'arm_mode':'delay_only'}),
        {'initial_state':'opposing','duration_ps':20,'position_mm':-5,'energy_pj':1,
         'second_pulse':{'position_mm':10,'energy_pj':2}},tmp_path)
    try:
        b.solver.advance(23)
        _,_,narrow=final_observation(b.solver,b.scale,0,20,initial_pulses=b.pulses)
        _,_,full=final_observation(b.solver,b.scale,0,0,initial_pulses=b.pulses)
        _,_,off_axis=final_observation(b.solver,b.scale,80,500,initial_pulses=b.pulses)
        assert narrow==full
        assert [p['energy_pj'] for p in narrow['pulses']]==[p['energy_pj'] for p in off_axis['pulses']]
        assert b.solver.step_number==23
    finally:b.close()


def test_separate_metrics_reject_dark_cw_and_ambiguous_multiple_pulses():
    import numpy as np
    s,initial,power,_=metric_example()
    for values in (np.zeros_like(power),np.ones_like(power)):
        result=separate_final_pulses(values,values,s,initial)
        assert result['count']==0 and result['pulses']==[None,None]
    values=np.zeros_like(power)
    for i in (10,len(values)//3,2*len(values)//3):values[i]=1
    result=separate_final_pulses(values,values,s,initial)
    assert result['status']=='ambiguous' and result['pulses']==[None,None]
    assert len(resolved_pulse_peaks([0,1,0,.1,1,0,0]))==2


@pytest.mark.parametrize('backend',['python','c'])
def test_fresh_sweep_matches_individual_tests(tmp_path,monkeypatch,backend):
    import numpy as np
    from diodesim.beam_test import blocks
    monkeypatch.setenv('DIODESIM_BACKEND',backend)
    p=plan();s=PulseSweep(p,tmp_path)
    try:
        while s.status=='running':s.advance(7)
        assert len(s.completed)==3
        for result,value in zip(s.completed,p['values']):
            b=BeamTest(Configuration.from_dict(p['config']).changed(absorber_bias_v=value),p['pulse'],tmp_path)
            try:
                b.solver.advance(p['steps'])
                assert result['energy_pj']==pytest.approx(b.snapshot()['energy_pj'],rel=1e-13)
                ix=int(np.argmin(abs(b.solver.x_um-p['profile_x_um'])))
                line=np.concatenate([abs(a[:,ix])**2*b.scale for a in blocks(b.solver)])
                assert result['final_fwhm_ps']==pytest.approx(pulse_fwhm_ps(line,b.solver.config.dt_ps),rel=1e-13)
                assert result['profile']['fwhm_ps']==result['final_fwhm_ps']
                assert result['steps']==23
                assert result['initial_energy_pj']==.001
                assert result['elapsed_ps']==pytest.approx(23*b.solver.config.dt_ps)
            finally:b.close()
        assert s.completed[0]['energy_pj']>s.completed[-1]['energy_pj']
        assert s.current is None
    finally:s.close()


@pytest.mark.parametrize('shift',[0,3,6])
def test_pulse_fwhm_interpolates_nearest_crossings_across_seam(shift):
    import numpy as np
    line=np.roll([0,.25,.75,1,.75,.25,0],shift)
    assert pulse_fwhm_ps(line,2)==pytest.approx(6)
    assert pulse_fwhm_ps(line*7,2)==pytest.approx(6)


@pytest.mark.parametrize('line',[[],[0],[0,0,0],[1,1,1],[.8,1,.8],[0,float('nan'),1]])
def test_pulse_fwhm_unavailable_without_bounded_peak(line):
    assert pulse_fwhm_ps(line,1) is None


def test_pulse_fwhm_uses_strongest_lobe_not_separate_peaks():
    assert pulse_fwhm_ps([0,1,0,0,.8,0,0],1)==pytest.approx(1)


def test_profile_fwhm_uses_full_resolution_independent_of_window():
    import numpy as np
    from diodesim.beam_sweep import pulse_profile
    dt=.05
    t=np.arange(100001)*dt
    period=len(t)*dt
    distance=(t-.37+period/2)%period-period/2
    line=np.exp(-4*np.log(2)*(distance/37.3)**2)
    widths=[]
    for window in (20,50,100,250,500,0):
        profile=pulse_profile(line,dt,0,0,window)
        widths.append(profile['fwhm_ps'])
        assert len(profile['x'])<=2000
    assert widths==[widths[0]]*6
    assert widths[0]==pytest.approx(37.3,abs=.002)


@pytest.mark.parametrize('backend',['python','c'])
@pytest.mark.parametrize('parameter,position,enabled',[
    ('gain_recovery_ps',2,'gain_enabled'),('absorber_recovery_ps',4.75,'absorber_enabled')])
def test_recovery_sweeps_include_zero_and_match_individual_tests(tmp_path,monkeypatch,backend,parameter,position,enabled):
    monkeypatch.setenv('DIODESIM_BACKEND',backend)
    p=plan(parameter=parameter,start=0,stop=10,step=5,
           pulse={'duration_ps':20,'position_mm':position,'energy_pj':1,enabled:True})
    sweep=PulseSweep(p,tmp_path)
    try:
        assert getattr(sweep.current.solver.config,parameter)==0
        while sweep.status=='running':sweep.advance(7)
        assert [row['value'] for row in sweep.completed]==[0,5,10]
        assert all(row['status']=='complete' for row in sweep.completed)
        for row in sweep.completed:
            b=BeamTest(Configuration.from_dict(p['config']).changed(**{parameter:row['value']}),p['pulse'],tmp_path)
            try:
                b.solver.advance(p['steps'])
                assert row['energy_pj']==pytest.approx(b.snapshot()['energy_pj'],rel=1e-13)
            finally:b.close()
        assert len({row['energy_pj'] for row in sweep.completed})==3
    finally:sweep.close()


@pytest.mark.parametrize('parameter',['gain_recovery_ps','absorber_recovery_ps'])
def test_recovery_sweep_negative_range_rejected(parameter):
    with pytest.raises(ValueError):plan(parameter=parameter,start=-1,stop=1,step=1)


def test_stop_retains_completed_discards_partial(tmp_path):
    s=PulseSweep(plan(),tmp_path)
    try:
        s.advance(23)
        assert len(s.completed)==1
        s.advance(3)
        assert s.current.solver.step_number==3
        s.stop();s.advance()
        assert s.status=='stopped' and s.current is None
        assert len(s.completed)==1
    finally:s.close()


@pytest.mark.parametrize('updates',[{'steps':0},{'steps':True},{'steps':1.5},
    {'step':0},{'stop':2},{'parameter':'seed'},{'pulse':[]},
    {'start':-1},{'start':3,'stop':6,'step':.001}])
def test_sweep_validation(updates):
    with pytest.raises(ValueError):plan(**updates)


def test_disabled_absorber_flat_sweep(tmp_path):
    s=PulseSweep(plan(pulse={'duration_ps':20,'energy_pj':2},steps=17),tmp_path)
    try:
        while s.status=='running':s.advance()
        assert all(r['energy_pj']==pytest.approx(2,rel=1e-12) for r in s.completed)
    finally:s.close()


def test_failed_point_retained_and_later_points_continue(tmp_path,monkeypatch):
    s=PulseSweep(plan(steps=1),tmp_path)
    original=s._create
    def create(index):
        if index==1:raise ValueError('point cannot be represented')
        return original(index)
    monkeypatch.setattr(s,'_create',create)
    try:
        while s.status=='running':s.advance()
        assert [r['status'] for r in s.completed]==['complete','failed','complete']
        assert s.completed[1]['error']=='point cannot be represented'
        assert s.current is None
    finally:s.close()


@pytest.mark.parametrize('backend',['python','c'])
@pytest.mark.parametrize('gain_enabled',[False,True])
def test_initial_energy_sweep_keeps_current_fixed(tmp_path,monkeypatch,backend,gain_enabled):
    monkeypatch.setenv('DIODESIM_BACKEND',backend)
    config={'nx':16,'nz':20,'arm_mode':'delay_only','gain_current_a':4}
    pulse={'duration_ps':20,'position_mm':2,'energy_pj':99,'gain_enabled':gain_enabled}
    p=plan(config=config,pulse=pulse,parameter='initial_energy_pj',start=.001,stop=.003,step=.001)
    s=PulseSweep(p,tmp_path)
    try:
        assert s.current.solver.config.gain_current_a==4
        assert s.current.energy==.001
        while s.status=='running':s.advance(7)
        assert [r['initial_energy_pj'] for r in s.completed]==[.001,.002,.003]
        for row in s.completed:
            b=BeamTest(Configuration.from_dict(config),{**pulse,'energy_pj':row['value']},tmp_path)
            try:
                b.solver.advance(p['steps'])
                assert row['energy_pj']==pytest.approx(b.snapshot()['energy_pj'],rel=1e-13)
                assert row['energy_ratio']==pytest.approx(row['energy_pj']/row['value'])
                if not gain_enabled:assert row['energy_ratio']==pytest.approx(1,rel=1e-12)
                else:assert row['energy_ratio']>1
            finally:b.close()
        assert s.plan['config']['gain_current_a']==4
        assert s.plan['pulse']['energy_pj']==99
        assert pulse['energy_pj']==99
    finally:s.close()


@pytest.mark.parametrize('value',[0,-1,1e13])
def test_initial_energy_range_validation(value):
    with pytest.raises(ValueError):
        plan(parameter='initial_energy_pj',start=value,stop=value,step=1)


def test_initial_energy_not_available_in_main_noise_sweep():
    from diodesim.server import sweep_plan
    with pytest.raises(ValueError):
        sweep_plan({'parameter':'initial_energy_pj','start':1,'stop':2,'step':1})


@pytest.mark.parametrize('backend',['python','c'])
@pytest.mark.parametrize('gain_enabled',[False,True])
def test_duration_sweep_keeps_energy_fixed_and_matches_individual_tests(tmp_path,monkeypatch,backend,gain_enabled):
    monkeypatch.setenv('DIODESIM_BACKEND',backend)
    pulse={'duration_ps':40,'position_mm':2,'energy_pj':.001,'gain_enabled':gain_enabled}
    p=plan(parameter='duration_ps',start=10,stop=30,step=10,pulse=pulse)
    sweep=PulseSweep(p,tmp_path)
    try:
        assert sweep.current.fwhm==10
        assert sweep.current.energy==.001
        while sweep.status=='running':sweep.advance(7)
        assert [row['value'] for row in sweep.completed]==[10,20,30]
        assert [row['initial_duration_ps'] for row in sweep.completed]==[10,20,30]
        for row in sweep.completed:
            assert row['status']=='complete'
            assert row['initial_energy_pj']==.001
            b=BeamTest(Configuration.from_dict(p['config']),{**pulse,'duration_ps':row['value']},tmp_path)
            try:
                b.solver.advance(p['steps'])
                assert row['energy_pj']==pytest.approx(b.snapshot()['energy_pj'],rel=1e-13)
                if not gain_enabled:assert row['energy_ratio']==pytest.approx(1,rel=1e-12)
            finally:b.close()
        assert sweep.initial_profile['duration_ps']==10
        assert sweep.initial_profile['energy_pj']==.001
        assert sweep.plan['pulse']['duration_ps']==40
        assert pulse['duration_ps']==40
    finally:sweep.close()


@pytest.mark.parametrize('value',[0,-1,.001,1000])
def test_duration_sweep_range_validation(value):
    with pytest.raises(ValueError):
        plan(parameter='duration_ps',start=value,stop=value,step=1)


def test_duration_range_validates_later_points_and_main_sweep_scope():
    from diodesim.server import sweep_plan
    with pytest.raises(ValueError):
        plan(parameter='duration_ps',start=10,stop=1000,step=990)
    with pytest.raises(ValueError):
        sweep_plan({'parameter':'duration_ps','start':10,'stop':30,'step':10})


@pytest.mark.parametrize('backend',['python','c'])
@pytest.mark.parametrize('parameter,start,stop,step',[
    ('initial_energy_pj',1,3,1),('duration_ps',10,30,10)])
def test_opposing_sweeps_change_first_pulse_only(tmp_path,monkeypatch,backend,parameter,start,stop,step):
    monkeypatch.setenv('DIODESIM_BACKEND',backend)
    second={'duration_ps':30,'energy_pj':2,'width_um':70,'position_mm':10,'order':1}
    pulse={'initial_state':'opposing','duration_ps':20,'energy_pj':1,'position_mm':-5,'second_pulse':second}
    p=plan(parameter=parameter,start=start,stop=stop,step=step,pulse=pulse)
    sweep=PulseSweep(p,tmp_path)
    try:
        while sweep.status=='running':sweep.advance(7)
        assert len(sweep.completed)==3
        for row in sweep.completed:
            assert row['status']=='complete'
            first,other=row['initial_pulses']
            assert first['direction']=='right' and other['direction']=='left'
            for key,value in second.items():assert other[key]==value
            key='energy_pj' if parameter=='initial_energy_pj' else 'duration_ps'
            assert first[key]==row['value']
            assert row['initial_energy_pj']==(row['value']+2 if key=='energy_pj' else 3)
            assert row['energy_ratio']==pytest.approx(1,rel=2e-12)
            assert row['pulse_detection']['status']=='resolved'
            for measured,seed in zip(row['final_pulses'],row['initial_pulses']):
                assert measured['energy_pj']==pytest.approx(seed['energy_pj'],rel=2e-12)
                assert measured['energy_ratio']==pytest.approx(1,rel=2e-12)
                assert measured['fwhm_ps']>0
        assert sweep.initial_profile['pulse_count']==2
        assert sweep.plan['pulse']['second_pulse']==second
    finally:sweep.close()


@pytest.mark.parametrize('window',[20,1e6])
def test_final_profile_keeps_peak_scale_and_bounds_transport(tmp_path,window):
    import numpy as np
    from diodesim.beam_sweep import final_observation
    from diodesim.beam_test import blocks
    b=BeamTest(Configuration.from_dict({'nx':16,'nz':20,'arm_mode':'delay_only','temporal_substeps':2}),
               {'duration_ps':20,'position_mm':-1,'energy_pj':3,'power_scale':7},tmp_path)
    try:
        b.solver.advance(17)
        step=b.solver.step_number
        energy,profile=final_observation(b.solver,b.scale,80,window)
        ix=int(np.argmin(abs(b.solver.x_um-80)))
        full=np.concatenate([abs(a[:,ix])**2*b.scale for a in blocks(b.solver)])
        peak=int(np.argmax(full));dt=b.solver.config.dt_ps
        indices=(np.rint(np.array(profile['x'])/dt).astype(int)+peak)%len(full)
        np.testing.assert_allclose(profile['y'],full[indices],rtol=1e-14)
        assert max(profile['y'])==pytest.approx(max(full),rel=1e-14)
        assert profile['x'][int(np.argmax(profile['y']))]==0
        assert profile['actual_x_um']==b.solver.x_um[ix]
        assert len(profile['x'])<=2000
        assert all(a<b for a,b in zip(profile['x'],profile['x'][1:]))
        assert energy==pytest.approx(3,rel=1e-12)
        assert b.solver.step_number==step
        if window>1e5:assert profile['samples_in_window']>len(profile['x'])
    finally:b.close()


@pytest.mark.parametrize('updates',[{'profile_x_um':1e6},{'profile_x_um':float('nan')},
    {'profile_window_ps':-1},{'profile_window_ps':True}])
def test_profile_controls_validation(updates):
    with pytest.raises(ValueError):plan(**updates)


def test_profile_windows_preserve_fine_samples_and_full_cavity():
    import numpy as np
    from diodesim.beam_sweep import pulse_profile
    dt=.05
    line=np.random.default_rng(17).random(100001)
    line[2]=4  # Check wrapping across the cavity boundary as well.
    profile=pulse_profile(line,dt,0,0,100)
    assert set(profile['windows'])=={'20','50','100','250','500','0'}
    for key,curve in profile['windows'].items():
        width=float(key) or len(line)*dt
        x=np.array(curve['x'])
        indices=(np.rint(x/dt).astype(int)+2)%len(line)
        np.testing.assert_array_equal(curve['y'],line[indices])
        assert len(x)<=2000
        assert np.all(np.diff(x)>0)
        assert max(abs(x))<=width/2
        assert max(curve['y'])==4
    assert profile['windows']['20']['samples_in_window']==401
    assert profile['windows']['0']['samples_in_window']==len(line)
    assert profile['x']==profile['windows']['100']['x']
    full=pulse_profile(line,dt,0,0,0)
    assert full['x']==full['windows']['0']['x']
    assert plan(profile_window_ps=0)['profile_window_ps']==0


def test_sweep_profiles_keep_energy_scan_amplitude_scaling(tmp_path):
    import numpy as np
    s=PulseSweep(plan(parameter='initial_energy_pj',start=1,stop=3,step=1,
        pulse={'duration_ps':20},profile_x_um=80,profile_window_ps=100),tmp_path)
    try:
        b = s.current
        ix = int(np.argmin(abs(b.solver.x_um-80)))
        original = b.initial[:,ix].copy()*b.scale
        dt = b.solver.config.dt_ps
        while s.status=='running':s.advance()
        peaks=[max(r['profile']['y']) for r in s.completed]
        assert peaks[1]/peaks[0]==pytest.approx(2)
        assert peaks[2]/peaks[0]==pytest.approx(3)
        assert all(r['profile']['requested_x_um']==80 for r in s.completed)
        initial = s.state()['initial_profile']
        assert initial['energy_pj'] == 1
        assert initial['requested_x_um'] == 80
        assert initial['roundtrip_ps'] == len(original)*dt
        peak = int(np.argmax(original))
        assert initial['peak_time_ps'] == (peak+.5)*dt
        indices = (np.rint(np.array(initial['x'])/dt).astype(int)+peak)%len(original)
        np.testing.assert_array_equal(initial['y'], original[indices])
    finally:s.close()


@pytest.mark.parametrize('backend',['python','c'])
@pytest.mark.parametrize('orientation',['absorber_left','absorber_right'])
def test_carrier_histories_match_each_fine_step(tmp_path,monkeypatch,backend,orientation):
    import numpy as np
    monkeypatch.setenv('DIODESIM_BACKEND',backend)
    config={'nx':16,'nz':20,'temporal_substeps':2,'arm_mode':'delay_only','orientation':orientation}
    pulse={'duration_ps':20,'energy_pj':10,'position_mm':2.5,'gain_enabled':True,'absorber_enabled':True}
    p=plan(config=config,pulse=pulse,steps=113,start=4.8,stop=4.8,step=1,profile_x_um=80)
    sweep=PulseSweep(p,tmp_path)
    reference=BeamTest(Configuration.from_dict(config),pulse,tmp_path)
    try:
        ix=int(np.argmin(abs(reference.solver.x_um-80)))
        zs=reference.solver.probe_indices[4:6]
        expected=[reference.solver.carriers[zs,ix].copy()]
        for _ in range(113):
            reference.solver.advance(1)
            expected.append(reference.solver.carriers[zs,ix].astype(np.float32).astype(float))
        while sweep.status=='running':sweep.advance(17)
        h=sweep.completed[0]['carrier_history']
        assert h['samples']==114
        assert h['actual_x_um']==reference.solver.x_um[ix]
        for channel,name in enumerate(('gain','absorber')):
            np.testing.assert_allclose(h[name]['x'],np.arange(114)*reference.solver.config.dt_ps)
            np.testing.assert_allclose(h[name]['y'],np.array(expected)[:,channel],rtol=0,atol=0)
            assert h[name]['z_mm']==reference.solver.z_mm[zs[channel]]
    finally:sweep.close();reference.close()


def test_carrier_history_reduction_preserves_extrema_and_wraps_ring():
    import numpy as np
    from types import SimpleNamespace
    from diodesim.beam_sweep import CarrierHistory
    n=5000
    solver=SimpleNamespace(config=SimpleNamespace(dt_ps=.1),x_um=np.array([0.]),
        probe_indices=np.array([0,0,0,0,0,1]),z_mm=np.array([1.,4.75]),
        carriers=np.array([[.25],[.1]]),probe_traces=np.zeros((13,3,3),np.float32),step_number=0)
    history=CarrierHistory(solver,n,0)
    times=np.arange(1,n+1)
    values=np.column_stack((.5+.4*np.sin(times/11),.5+.4*np.cos(times/7))).astype(np.float32)
    for start in range(0,n,7):
        stop=min(n,start+7);indices=np.arange(start,stop)
        solver.probe_traces[indices%13,0,1:3]=values[start:stop]
        solver.step_number=stop
        history.collect(solver,start)
    h=history.snapshot()
    assert h['samples']==n+1
    for channel,name in enumerate(('gain','absorber')):
        curve=h[name]
        assert len(curve['x'])<=802
        assert curve['x'][0]==0 and curve['x'][-1]==500
        indices=np.rint(np.array(curve['x'][1:])/.1).astype(int)-1
        np.testing.assert_array_equal(curve['y'][1:],values[indices,channel])
        assert min(curve['y'])==min(float(history.initial[channel]),float(min(values[:,channel])))
        assert max(curve['y'])==max(float(history.initial[channel]),float(max(values[:,channel])))
