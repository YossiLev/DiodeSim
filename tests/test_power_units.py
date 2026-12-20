"""One shared power-density scale; conversion never changes propagation."""
import numpy as np
import pytest
from diodesim.config import Configuration
from diodesim.solver import TravelingWaveSolver
from diodesim.beam_test import BeamTest


def config(**changes):
    return Configuration.from_dict({'nx':16,'nz':20,'arm_mode':'delay_only',**changes})


@pytest.mark.parametrize('bad',[0,-1,True,float('nan'),1e16])
def test_scale_validation(bad):
    with pytest.raises(ValueError):config(power_density_scale=bad)


def test_default_scale_for_old_configuration():
    assert Configuration.from_dict({}).power_density_scale==1


def test_two_output_pulses_total_energy_and_power():
    c=config(power_density_scale=3)
    s=TravelingWaveSolver(c)
    n=c.roundtrip_steps;dt=c.dt_ps;dx=c.window_width_um/c.nx
    t=np.arange(n)*dt
    pulse=np.exp(-4*np.log(2)*((t-t[n//4])/10)**2)
    pulse*=300/(sum(pulse)*dt)  # physical W, exactly300pJ
    second=np.roll(pulse,n//2)
    watts=pulse+second
    s.output[:,0]=np.sqrt(watts/(c.power_density_scale*dx))
    s.output[:,1:]=0
    s.output_power[:]=np.sum(abs(s.output)**2,axis=1)
    s.history=[[1,600/c.power_density_scale]]
    s.step_number=n
    snap=s.snapshot(compression_gdd=0)
    assert snap['metrics']['output_energy_pj']==pytest.approx(600)
    assert snap['metrics']['peak_power_w']==pytest.approx(max(watts))
    assert snap['metrics']['average_output_power_w']==pytest.approx(600/(n*dt))
    assert max(snap['power']['train']['y'])==pytest.approx(max(watts))
    assert max(snap['power']['pulse']['y'])==pytest.approx(max(watts))
    np.testing.assert_allclose(snap['power']['pulse']['y'],snap['power']['compressed']['y'],atol=1e-13)
    assert snap['power']['history']['y']==pytest.approx([600])
    assert max(snap['pulse']['y'])==1  # legacy normalized diagnostics preserved
    assert snap['units']['power']=='W' and snap['units']['energy']=='pJ'


@pytest.mark.parametrize('backend',['python','c'])
def test_scale_does_not_change_fields_carriers_or_rng(monkeypatch,backend,tmp_path):
    monkeypatch.setenv('DIODESIM_BACKEND',backend)
    a=TravelingWaveSolver(config(power_density_scale=1))
    b=TravelingWaveSolver(config(power_density_scale=7))
    a.advance(75);b.advance(75)
    for name in ('plus','minus','carriers','output_power'):
        np.testing.assert_array_equal(getattr(a,name),getattr(b,name))
    x=a.snapshot();y=b.snapshot()
    assert y['metrics']['output_energy_pj']==pytest.approx(x['metrics']['output_energy_pj']*7)
    assert y['metrics']['peak_power_w']==pytest.approx(x['metrics']['peak_power_w']*7)
    assert a.rng_plus.bit_generator.state==b.rng_plus.bit_generator.state
    b.save(tmp_path/'units.npz')
    restored=TravelingWaveSolver.load(tmp_path/'units.npz')
    assert restored.config.power_density_scale==7
    assert restored.snapshot()['metrics']['output_energy_pj']==pytest.approx(y['metrics']['output_energy_pj'])


def test_bench_uses_setup_scale_for_requested_energy(tmp_path):
    cfg=config(power_density_scale=4)
    b=BeamTest(cfg,{'duration_ps':20,'energy_pj':5},tmp_path)
    try:
        assert b.scale==4
        assert b.snapshot()['energy_pj']==pytest.approx(5)
        assert b.snapshot()['config']['power_density_scale']==4
    finally:b.close()
