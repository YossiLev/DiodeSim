"""Operating-parameter changes preserve dynamic state and fixed cavity timing."""
import copy

import numpy as np
import pytest

from diodesim.config import Configuration, RECOVERY_EPSILON_PS
from diodesim.solver import DelayArm, TravelingWaveSolver, temporal_kernel


def make(monkeypatch, backend='python', **settings):
    monkeypatch.setenv('DIODESIM_BACKEND', backend)
    return TravelingWaveSolver(Configuration.from_dict({'nx':16,'nz':20, **settings}))


@pytest.mark.parametrize('backend', ['python', 'c'])
@pytest.mark.parametrize('recovery',[(1700,35),(0,0)])
def test_coefficients_preserve_state_then_change_evolution(monkeypatch, backend, tmp_path,recovery):
    s = make(monkeypatch, backend, temporal_substeps=2)
    s.advance_roundtrips()
    before = {name:getattr(s,name).copy() for name in
              ('plus','minus','carriers','plus_history','minus_history','output','probe_traces')}
    rng = copy.deepcopy(s.rng_plus.bit_generator.state)
    indices = s.step_number, s.left.index, s.right.index
    arm = s.left
    result = s.update_parameters({'gain_current_a':7,'absorber_bias_v':5.3,'output_fraction':.7,
                                 'gain_recovery_ps':recovery[0],'absorber_recovery_ps':recovery[1]})
    assert len(result['updated']) == 5
    assert s.left is arm
    assert (s.step_number,s.left.index,s.right.index) == indices
    assert s.rng_plus.bit_generator.state == rng
    for name, value in before.items():
        np.testing.assert_array_equal(getattr(s,name),value)
    assert s.pump == pytest.approx(7/8)
    s.save(tmp_path/'live.npz')
    r = TravelingWaveSolver.load(tmp_path/'live.npz')
    assert r.parameter_changes == s.parameter_changes
    assert r.config == s.config
    s.advance(97);r.advance(97)
    np.testing.assert_array_equal(s.plus,r.plus)
    np.testing.assert_array_equal(s.carriers,r.carriers)


@pytest.mark.parametrize('backend',['python','c'])
@pytest.mark.parametrize('value',[0,1e-15])
def test_recovery_floor_matches_epsilon_and_preserves_raw_config(monkeypatch,tmp_path,backend,value):
    settings={'gain_recovery_ps':value,'absorber_recovery_ps':value,
              'absorber_bias_v':6,'arm_mode':'delay_only','noise_amplitude':0}
    s=make(monkeypatch,backend,**settings)
    reference=make(monkeypatch,backend,**{**settings,'gain_recovery_ps':RECOVERY_EPSILON_PS,
                                         'absorber_recovery_ps':RECOVERY_EPSILON_PS})
    assert s.config.to_dict()['gain_recovery_ps']==value
    assert s.config.to_dict()['absorber_recovery_ps']==value
    assert s.config.recovery_times_ps==(RECOVERY_EPSILON_PS,RECOVERY_EPSILON_PS)
    for solver in (s,reference):
        solver.plus.fill(.2)
        solver.minus.fill(.1)
        solver.carriers.fill(.4)
    with np.errstate(divide='raise',invalid='raise',over='raise'):
        s.advance(31);reference.advance(31)
    for name in ('plus','minus','carriers'):
        assert np.isfinite(getattr(s,name)).all()
        np.testing.assert_array_equal(getattr(s,name),getattr(reference,name))
    assert np.all((s.carriers>=0)&(s.carriers<=1))
    s.save(tmp_path/'recovery.npz')
    restored=TravelingWaveSolver.load(tmp_path/'recovery.npz')
    assert restored.config.gain_recovery_ps==value
    assert restored.config.absorber_recovery_ps==value
    s.advance(17);restored.advance(17)
    np.testing.assert_array_equal(s.plus,restored.plus)
    np.testing.assert_array_equal(s.carriers,restored.carriers)


@pytest.mark.parametrize('name',['gain_recovery_ps','absorber_recovery_ps'])
@pytest.mark.parametrize('value',[-1,float('nan'),float('inf'),True,1e8])
def test_recovery_rejects_invalid_values(name,value):
    with pytest.raises(ValueError):
        Configuration.from_dict({name:value})


def test_arm_filter_remap_uses_chronological_raw_history():
    n = 4
    old = DelayArm(300,n,np.ones(n,complex),np.ones(65)/65)
    inputs = np.arange(500*n).reshape(500,n).astype(complex)
    for row in inputs:
        old.step(row)
    # New shorter filter retains all required inputs exactly, after a partial cache.
    new, missing = old.with_kernel(np.ones(33)/33)
    assert missing == 0
    raw = np.concatenate((new.history,new.buffer))
    np.testing.assert_array_equal(raw,inputs[-len(raw):])
    assert len(new.buffer)+len(new.kernel)//2 == 300
    expected = new._filtered(new.buffer,new.fft_size,new.kernel_fft)[0]
    np.testing.assert_allclose(new.step(np.zeros(n)),expected)
    # Longer window needs an explicit older prefix; keep all available inputs.
    larger, missing = old.with_kernel(np.ones(129)/129)
    raw = np.concatenate((larger.history,larger.buffer))
    assert missing == 32
    np.testing.assert_array_equal(raw[:missing],0)
    np.testing.assert_array_equal(raw[missing:],inputs[-(len(raw)-missing):])


@pytest.mark.parametrize('new_gdd', [.05, 120, -120])
def test_gdd_preserves_delay_checkpoint_and_backends(monkeypatch, new_gdd, tmp_path):
    s = make(monkeypatch,'python')
    c = make(monkeypatch,'c')
    s.advance_roundtrips();c.advance_roundtrips()
    n, delays = s.config.roundtrip_steps, s.config.delay_steps
    for solver in (s,c):
        fields = solver.plus.copy()
        result = solver.update_parameters({'grating_gdd_ps2':new_gdd})
        if abs(new_gdd)>100:
            assert result['filter_history_padded_samples'] > 0
        np.testing.assert_array_equal(fields,solver.plus)
        assert solver.config.roundtrip_steps == n and solver.config.delay_steps == delays
        assert len(solver.left.buffer)+len(solver.left.kernel)//2 == delays[0]
        np.testing.assert_array_equal(solver.left.kernel,temporal_kernel(solver.config))
        assert solver.left.cache_index == solver.left.block_size
    s.advance(173);c.advance(173)
    np.testing.assert_allclose(s.plus,c.plus,rtol=3e-10,atol=1e-13)
    c.save(tmp_path/'gdd.npz')
    r = TravelingWaveSolver.load(tmp_path/'gdd.npz')
    assert r.parameter_changes == c.parameter_changes
    c.advance(83);r.advance(83)
    np.testing.assert_array_equal(c.plus,r.plus)


def test_reject_invalid_without_mutation_and_bypass(monkeypatch):
    s = make(monkeypatch,arm_mode='delay_only')
    config, arm = s.config, s.left
    for updates in ({'nx':32},{'output_fraction':2},{'gain_current_a':True},[],
                    {'grating_gdd_ps2':1e9}):
        with pytest.raises(ValueError):
            s.update_parameters(updates)
        assert s.config is config and s.left is arm and not s.parameter_changes
    result = s.update_parameters({'grating_gdd_ps2':5})
    assert result['filter_history_padded_samples'] == 0 and s.left is arm
    assert s.update_parameters({'grating_gdd_ps2':5})['updated'] == {}
    s.advance(1)
    with pytest.raises(ValueError,match='boundary'):
        s.update_parameters({'gain_current_a':6})
