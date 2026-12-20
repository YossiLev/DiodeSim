"""Fresh deterministic single pulses, exact step targets and small sweep results."""
import pytest
from diodesim.beam_sweep import PulseSweep
from diodesim.beam_test import BeamTest
from diodesim.config import Configuration
from diodesim.server import pulse_sweep_plan


def plan(**updates):
    return pulse_sweep_plan({'config':{'nx':16,'nz':20,'arm_mode':'delay_only'},
        'pulse':{'duration_ps':20,'position_mm':4.75,'energy_pj':.001,'absorber_enabled':True},
        'parameter':'absorber_bias_v','start':3,'stop':6,'step':1.5,'steps':23,**updates})


@pytest.mark.parametrize('backend',['python','c'])
def test_fresh_sweep_matches_individual_tests(tmp_path,monkeypatch,backend):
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
                assert result['steps']==23
                assert result['initial_energy_pj']==.001
                assert result['elapsed_ps']==pytest.approx(23*b.solver.config.dt_ps)
            finally:b.close()
        assert s.completed[0]['energy_pj']>s.completed[-1]['energy_pj']
        assert s.current is None
    finally:s.close()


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
