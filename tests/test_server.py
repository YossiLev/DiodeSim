import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from diodesim.server import create_server, sweep_plan
from diodesim.config import Configuration


def test_sweep_plan_validation():
    plan = sweep_plan({"parameter": "absorber_bias_v", "start": 4.2, "stop": 4.8,
                       "step": .2, "replicates": 3, "roundtrips": 1})
    assert plan["values"] == [4.2, 4.4, 4.6, 4.8]
    for update in [{"step": 0}, {"replicates": True}, {"roundtrips": -1}, {"parameter": "seed"},
                   {"start": float("inf")}, {"step": 1e-20}]:
        with pytest.raises(ValueError):
            sweep_plan({"parameter": "absorber_bias_v", "start": 4, "stop": 5, "step": .2, **update})


@pytest.fixture
def service(tmp_path):
    server = create_server(0, tmp_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"

    def request(path, data=None):
        payload = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(url+path, data=payload,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as response:
            if path == "/":
                return response.read().decode()
            if path.startswith("/api/recording/frame"):
                return response.read()
            return json.load(response)
    try:
        yield request
    finally:
        server.shutdown()
        server.server_close()
        server.app.close()
        thread.join(timeout=3)


def wait_for(request, path, predicate, timeout=15):
    end = time.monotonic()+timeout
    while time.monotonic() < end:
        value = request(path)
        if predicate(value):
            return value
        time.sleep(.1)
    raise AssertionError(f"Timeout waiting for {path}")


def test_http_increment_checkpoint_resume_and_sweep(service):
    req = service
    assert "DiodeSim" in req("/")
    c = Configuration.from_dict({"nx": 16, "nz": 20}).to_dict()
    req("/api/reset", {"config": c})
    req("/api/advance", {"roundtrips": 1})
    done = wait_for(req, "/api/state", lambda s: s["status"] == "paused" and s["snapshot"]["roundtrip"] == 1)
    assert done["snapshot"]["metrics"]["output_energy_au"] > 0
    saved = req("/api/checkpoint", {"label": "Integration test"})
    req("/api/advance", {"roundtrips": 1})
    uninterrupted = wait_for(req, "/api/state", lambda s: s["status"] == "paused" and s["snapshot"]["roundtrip"] == 2)
    req("/api/load", {"id": saved["id"]})
    req("/api/advance", {"roundtrips": 1})
    resumed = wait_for(req, "/api/state", lambda s: s["status"] == "paused" and s["snapshot"]["roundtrip"] == 2)
    assert resumed["snapshot"] == uninterrupted["snapshot"]
    assert len(req("/api/runs")) == 1
    assert req("/api/runs/"+saved["id"])["info"]["label"] == "Integration test"
    req("/api/sweep", {"config": c, "parameter": "absorber_bias_v", "start": 4.7,
                        "stop": 4.8, "step": .1, "roundtrips": 1, "replicates": 1})
    study = wait_for(req, "/api/study", lambda s: s["status"] == "complete")
    assert len(study["completed"]) == 2
    assert all(j["status"] == "complete" for j in study["completed"])
    assert study["completed"][0]["seed"] == study["completed"][1]["seed"]
    assert len(req("/api/runs")) == 3


def test_api_rejects_invalid_config_without_replacing_state(service):
    before = service("/api/state")
    with pytest.raises(urllib.error.HTTPError) as error:
        service("/api/reset", {"config": {"nx": 2}})
    assert error.value.code == 400
    assert service("/api/state")["snapshot"]["config"] == before["snapshot"]["config"]


def test_manual_pause_stops_at_roundtrip_boundary(service):
    service("/api/reset", {"config": Configuration.from_dict({"nx": 16, "nz": 20}).to_dict()})
    for interval in (0, 101, 1.5, True):
        with pytest.raises(urllib.error.HTTPError) as error:
            service("/api/advance", {"roundtrips": 100, "graphics_interval": interval})
        assert error.value.code == 400
    service("/api/advance", {"roundtrips": 100, "graphics_interval": 100})
    live = service("/api/state")
    assert live["status"] == "running"
    # Cached graphics stay at the last boundary; separate scalar progress is live.
    assert live["snapshot"]["step"] == 0
    assert live["progress"]["step"] >= live["snapshot"]["step"]
    service("/api/pause", {})
    state = wait_for(service, "/api/state", lambda s: s["status"] == "paused")
    snap = state["snapshot"]
    assert snap["step"] == state["progress"]["step"]
    assert snap["step"] % snap["derived"]["roundtrip_steps"] == 0
    assert snap["roundtrip"] < 100
    assert snap["analysis"]["current"]
    assert not snap["analysis"]["deferred"]


def test_graph_revision_avoids_resending_arrays_and_refreshes_on_completion(service):
    initial = service("/api/state")
    revision = initial["snapshot_revision"]
    scalar = service("/api/state?since_snapshot="+revision)
    assert "snapshot" not in scalar
    assert "progress" in scalar
    assert len(json.dumps(scalar)) < 1024
    service("/api/advance", {"roundtrips": 1})
    final = wait_for(service, "/api/state?since_snapshot="+revision,
                     lambda s: s["status"] == "paused" and s.get("snapshot", {}).get("roundtrip") == 1)
    assert final["snapshot_revision"] != revision
    assert final["snapshot"]["analysis"]["current"]
    assert final["progress"]["step"] == final["snapshot"]["step"]
    assert "snapshot" not in service("/api/state?since_snapshot="+final["snapshot_revision"])
    # Starting over at the same step must still invalidate the graphical cache.
    service("/api/reset", {"config": initial["snapshot"]["config"]})
    reset = service("/api/state?since_snapshot="+final["snapshot_revision"])
    assert reset["snapshot"]["step"] == 0
    assert reset["snapshot_revision"] != final["snapshot_revision"]


def test_section_delay_mode_survives_api_checkpoint_load(service):
    config = Configuration.from_dict({"nx": 16, "nz": 20, "temporal_substeps": 5,
                                      "arm_mode": "delay_only"}).to_dict()
    service("/api/reset", {"config": config})
    service("/api/advance", {"roundtrips": 1})
    done = wait_for(service, "/api/state", lambda s: s["status"] == "paused" and s["snapshot"]["roundtrip"] == 1)
    assert done["snapshot"]["config"]["temporal_substeps"] == 5
    saved = service("/api/checkpoint", {"label": "Section delay test"})
    service("/api/reset", {"config": {"nx": 16, "nz": 20}})
    service("/api/load", {"id": saved["id"]})
    restored = service("/api/state")
    assert restored["snapshot"] == done["snapshot"]


def test_on_demand_recording_api_pauses_and_streams_individual_frames(service):
    import numpy as np
    req = service
    c = Configuration.from_dict({"nx":16,"nz":20,"temporal_substeps":2,"arm_mode":"delay_only"})
    req("/api/reset", {"config":c.to_dict()})
    req("/api/record", {})
    ready = wait_for(req, "/api/state", lambda s:s["status"]=="paused" and s.get("recording_status")=="ready",timeout=30)
    meta = ready["recording"]
    assert ready["snapshot"]["step"] == meta["end_step"] == c.roundtrip_steps
    assert 1 <= len(meta["clips"]) <= 3
    clip = meta["clips"][0]
    raw = req(f'/api/recording/frame?id={meta["id"]}&clip=0&frame={clip["peak_frame"]}')
    data = np.frombuffer(raw,dtype="<f4")
    frame = data[:3*20*16].reshape(3,20,16)
    air = data[3*20*16:3*20*16+2*40*16].reshape(2,40,16)
    peak = ready["snapshot"]["diode_captures"]["events"][0]["maps"]
    np.testing.assert_allclose(frame,np.array([peak["plus"],peak["minus"],peak["carriers"]]),rtol=1e-6,atol=1e-20)
    expected_air = ready["snapshot"]["diode_captures"]["events"][0]["near_field"]
    for direction, key in enumerate(("plus", "minus")):
        expected = np.array([row if row is not None else [float("nan")]*16 for row in expected_air[key]])
        np.testing.assert_allclose(air[direction],expected,rtol=1e-6,atol=1e-18,equal_nan=True)
    assert meta["near_field"]["z_mm"] == expected_air["z_mm"]
    revision = ready["snapshot_revision"]
    scalar = req("/api/state?since_snapshot="+revision)
    assert "snapshot" not in scalar
    assert "recording" not in scalar
    assert len(json.dumps(scalar)) < 1024
    assert "frames.bin" not in json.dumps(scalar)
    for suffix in ("clip=0&frame=-1", "clip=20&frame=0", "clip=bad&frame=0"):
        with pytest.raises(urllib.error.HTTPError):
            req(f'/api/recording/frame?id={meta["id"]}&{suffix}')
    # Playback does not advance the state; another ordinary step does not replace the movie.
    assert req("/api/state")["snapshot"]["step"] == c.roundtrip_steps
    req("/api/advance", {"roundtrips":1})
    resumed = wait_for(req,"/api/state",lambda s:s["status"]=="paused" and s["snapshot"]["roundtrip"]==2)
    assert resumed["recording"]["id"] == meta["id"]
    req("/api/record", {})
    replaced = wait_for(req,"/api/state",lambda s:s["status"]=="paused" and s.get("recording_status")=="ready" and s["recording"]["id"]!=meta["id"],timeout=30)
    assert replaced["snapshot"]["roundtrip"] == 3
    with pytest.raises(urllib.error.HTTPError):
        req(f'/api/recording/frame?id={meta["id"]}&clip=0&frame=0')
    req("/api/reset", {"config":c.to_dict()})
    assert req("/api/state")["recording"] is None


def test_record_during_run_selects_following_complete_roundtrip(service):
    req = service
    c = Configuration.from_dict({"nx":16,"nz":20,"arm_mode":"delay_only"})
    req("/api/reset", {"config":c.to_dict()})
    req("/api/advance", {"roundtrips":100})
    req("/api/record", {})
    ready=wait_for(req,"/api/state",lambda s:s["status"]=="paused" and s.get("recording_status")=="ready",timeout=30)
    assert 2 <= ready["recording"]["roundtrip"] < 100
    assert ready["recording"]["end_step"] == ready["snapshot"]["step"]
    assert ready["recording"]["start_step"]+c.roundtrip_steps == ready["snapshot"]["step"]


def test_local_diode_probes_api(service):
    c = Configuration.from_dict({"nx": 16, "nz": 20}).to_dict()
    service('/api/reset', {'config': c})
    service('/api/probes', {'x_um': [0, 60, -70]})
    initial = service('/api/state')['snapshot']['diode_probes']
    assert initial['samples'] == 0
    assert [p['requested_x_um'] for p in initial['plots']] == [0, 60, -70]
    service('/api/advance', {'roundtrips': 1})
    state = wait_for(service, '/api/state', lambda s: s['status'] == 'paused' and s['snapshot']['roundtrip'] == 1)
    trace = state['snapshot']['diode_probes']
    assert trace['complete'] and trace['samples'] == state['snapshot']['derived']['roundtrip_steps']
    assert all(len(p['x']) == len(p['beam']) == len(p['gain']) == len(p['absorber']) for p in trace['plots'])
    before = state['snapshot']['step']
    with pytest.raises(urllib.error.HTTPError):
        service('/api/probes', {'x_um': [0, 1, 1e9]})
    assert service('/api/state')['snapshot']['diode_probes'] == trace
    service('/api/probes', {'x_um': [0, 80, -80]})
    changed = service('/api/state')['snapshot']
    assert changed['step'] == before and changed['diode_probes']['samples'] == 0


def test_continue_applies_only_allowed_parameters(service):
    config = Configuration.from_dict({'nx':16,'nz':20}).to_dict()
    service('/api/reset', {'config':config})
    service('/api/advance', {'roundtrips':1})
    before = wait_for(service,'/api/state',lambda s:s['status']=='paused' and s['snapshot']['roundtrip']==1)
    for payload in ({'roundtrips':1,'updates':{'nx':32}},
                    {'roundtrips':0,'updates':{'gain_current_a':7}},
                    {'roundtrips':1,'updates':{'output_fraction':5}}):
        with pytest.raises(urllib.error.HTTPError):
            service('/api/advance',payload)
        now = service('/api/state')
        assert now['snapshot']['step'] == before['snapshot']['step']
        assert now['snapshot']['config'] == config
        assert now['status'] == 'paused'
    updates = {'gain_current_a':7,'absorber_bias_v':5.1,'output_fraction':.8,
               'grating_gdd_ps2':120,'gain_recovery_ps':1800,'absorber_recovery_ps':35}
    response = service('/api/advance',{'roundtrips':1,'updates':updates})
    assert set(response['updated']) == set(updates)
    done = wait_for(service,'/api/state',lambda s:s['status']=='paused' and s['snapshot']['roundtrip']==2)
    for key,value in updates.items():
        assert done['snapshot']['config'][key] == value
    assert done['snapshot']['config']['nz'] == config['nz']
    assert done['snapshot']['parameter_changes'][-1]['step'] == before['snapshot']['step']


def test_single_pulse_bench_isolated_incremental_and_readonly_lineouts(service):
    before=service('/api/state')['snapshot']
    c=Configuration.from_dict({'nx':16,'nz':20,'arm_mode':'delay_only','temporal_substeps':2}).to_dict()
    service('/api/test/initialize',{'config':c,'pulse':{'duration_ps':20,'energy_pj':7,'position_mm':-10}})
    original=service('/api/test/state')
    assert original['snapshot']['initial_energy_pj']==pytest.approx(7)
    assert original['snapshot']['energy_ratio']==pytest.approx(1)
    assert original['snapshot']['step']==0
    service('/api/test/advance',{'steps':19})
    one=wait_for(service,'/api/test/state',lambda s:s['status']=='paused' and s['snapshot']['step']==19)
    assert one['snapshot']['energy_ratio']==pytest.approx(1)
    assert one['snapshot']['spatial']['initial']==original['snapshot']['spatial']['initial']
    service('/api/test/lineout',{'x_um':80,'shift_ps':13,'view_ps':0,'plot_shift_ps':-25,
        'spatial_x_um':60,'spatial_half_range_mm':35})
    line=service('/api/test/state')
    assert line['snapshot']['step']==19
    assert line['snapshot']['requested_x_um']==80
    assert line['snapshot']['plot_shift_ps']==-25
    assert line['snapshot']['plot_bounds_ps']==[0,line['snapshot']['roundtrip_ps']]
    assert line['snapshot']['spatial']['requested_x_um']==60
    assert line['snapshot']['spatial']['half_range_mm']==35
    assert line['snapshot']['energy_pj']==one['snapshot']['energy_pj']
    service('/api/test/advance',{'steps':23})
    two=wait_for(service,'/api/test/state',lambda s:s['status']=='paused' and s['snapshot']['step']==42)
    assert two['snapshot']['spatial']['initial']==line['snapshot']['spatial']['initial']
    assert two['snapshot']['plot_shift_ps']==-25
    with pytest.raises(urllib.error.HTTPError):
        service('/api/test/lineout',{'x_um':0,'plot_shift_ps':True})
    assert service('/api/test/state')['snapshot']==two['snapshot']
    with pytest.raises(urllib.error.HTTPError):
        service('/api/test/lineout',{'spatial_x_um':0,'spatial_half_range_mm':0})
    assert service('/api/test/state')['snapshot']==two['snapshot']
    assert two['snapshot']['initial_energy_pj']==original['snapshot']['initial_energy_pj']
    assert service('/api/state')['snapshot']==before
    with pytest.raises(urllib.error.HTTPError):
        service('/api/test/initialize',{'config':c,'pulse':{'energy_pj':-1}})
    assert service('/api/test/state')['snapshot']['step']==42
    revision=two['snapshot_revision']
    assert 'snapshot' not in service('/api/test/state?since_snapshot='+revision)
    service('/api/test/advance',{'steps':20000000})
    service('/api/test/pause',{})
    paused=wait_for(service,'/api/test/state',lambda s:s['status']=='paused')
    assert paused['snapshot']['step']<20000042
    assert service('/api/state')['snapshot']==before


def test_opposing_pulse_initialization_and_validation_preserve_live_state(service):
    before=service('/api/state')['snapshot']
    config={'nx':16,'nz':20,'arm_mode':'delay_only','temporal_substeps':2}
    pulse={'initial_state':'opposing','duration_ps':20,'energy_pj':2,'position_mm':-5,
           'second_pulse':{'duration_ps':30,'energy_pj':3,'position_mm':10,'width_um':70,'order':1}}
    service('/api/test/initialize',{'config':config,'pulse':pulse})
    initial=service('/api/test/state')['snapshot']
    assert initial['initial_state']=='opposing'
    assert len(initial['pulses'])==2
    assert initial['initial_energy_pj']==pytest.approx(5)
    service('/api/test/advance',{'steps':37})
    done=wait_for(service,'/api/test/state',lambda s:s['status']=='paused' and s['snapshot']['step']==37)
    assert done['snapshot']['energy_ratio']==pytest.approx(1)
    with pytest.raises(urllib.error.HTTPError):
        service('/api/test/initialize',{'config':config,'pulse':{**pulse,'second_pulse':{'energy_pj':-1}}})
    assert service('/api/test/state')['snapshot']==done['snapshot']
    assert service('/api/state')['snapshot']==before
    service('/api/test/sweep',{'config':config,'pulse':pulse,'parameter':'duration_ps',
        'start':10,'stop':30,'step':10,'steps':23})
    sweep=wait_for(service,'/api/test/sweep',lambda s:s['status']=='complete')
    assert [r['initial_duration_ps'] for r in sweep['completed']]==[10,20,30]
    assert all(r['initial_pulses'][1]['duration_ps']==30 for r in sweep['completed'])
    assert all(r['initial_energy_pj']==5 for r in sweep['completed'])
    assert all(r['pulse_detection']['count']==2 for r in sweep['completed'])
    for row in sweep['completed']:
        assert len(row['final_pulses'])==2
        assert sum(p['energy_pj'] for p in row['final_pulses'])==pytest.approx(row['energy_pj'])
        for measured,initial_pulse in zip(row['final_pulses'],row['initial_pulses']):
            assert measured['energy_ratio']==pytest.approx(measured['energy_pj']/initial_pulse['energy_pj'])
    assert service('/api/test/state')['snapshot']==done['snapshot']
    assert service('/api/state')['snapshot']==before


def test_single_pulse_sweep_isolated_results_stop_and_validation(service):
    before=service('/api/state')['snapshot']
    config={'nx':16,'nz':20,'arm_mode':'delay_only'}
    service('/api/test/initialize',{'config':config,'pulse':{'duration_ps':20,'energy_pj':2}})
    single=service('/api/test/state')['snapshot']
    payload={'config':config,'pulse':{'duration_ps':20,'energy_pj':.001,
        'position_mm':4.75,'absorber_enabled':True},'parameter':'absorber_bias_v',
        'start':3,'stop':6,'step':1.5,'steps':23}
    service('/api/test/sweep',payload)
    done=wait_for(service,'/api/test/sweep',lambda s:s['status']=='complete')
    assert [p['value'] for p in done['completed']]==[3,4.5,6]
    assert all(p['steps']==23 for p in done['completed'])
    assert done['completed'][0]['energy_pj']>done['completed'][-1]['energy_pj']
    assert service('/api/test/state')['snapshot']==single
    assert service('/api/state')['snapshot']==before
    for updates in [{'steps':True},{'pulse':{'energy_pj':-1}},{'step':0}]:
        with pytest.raises(urllib.error.HTTPError):
            service('/api/test/sweep',{**payload,**updates})
        assert service('/api/test/sweep')['completed']==done['completed']
    service('/api/test/sweep',{**payload,'steps':20_000_000})
    service('/api/test/sweep/stop',{})
    stopped=wait_for(service,'/api/test/sweep',lambda s:s['status']=='stopped')
    assert len(stopped['completed'])<3
    assert service('/api/test/state')['snapshot']==single
    assert service('/api/state')['snapshot']==before
    service('/api/test/sweep',{**payload,'parameter':'initial_energy_pj','start':1,'stop':3,
        'step':1,'pulse':{'duration_ps':20,'energy_pj':99},'profile_window_ps':0})
    energies=wait_for(service,'/api/test/sweep',lambda s:s['status']=='complete')
    assert [r['initial_energy_pj'] for r in energies['completed']]==[1,2,3]
    assert all(r['energy_ratio']==pytest.approx(1) for r in energies['completed'])
    profiles=[r['profile'] for r in energies['completed']]
    assert all(len(p['x'])==len(p['y']) and 0 in p['x'] for p in profiles)
    assert all(set(p['windows'])=={'20','50','100','250','500','0'} for p in profiles)
    assert all(p['x']==p['windows']['0']['x'] for p in profiles)
    assert max(profiles[2]['y'])/max(profiles[0]['y'])==pytest.approx(3)
    service('/api/test/sweep',{**payload,'parameter':'duration_ps','start':10,'stop':30,
        'step':10,'pulse':{'duration_ps':40,'energy_pj':2}})
    durations=wait_for(service,'/api/test/sweep',lambda s:s['status']=='complete')
    assert [r['initial_duration_ps'] for r in durations['completed']]==[10,20,30]
    assert all(r['initial_energy_pj']==2 for r in durations['completed'])
    assert all(r['final_fwhm_ps']>0 and r['final_fwhm_ps']==r['profile']['fwhm_ps'] for r in durations['completed'])
    assert durations['initial_profile']['duration_ps']==10
    with pytest.raises(urllib.error.HTTPError):
        service('/api/test/sweep',{**payload,'parameter':'duration_ps','start':0,'stop':20,'step':10})
    assert service('/api/test/sweep')['completed']==durations['completed']
    for point in energies['completed']:
        h=point['carrier_history']
        assert h['samples']==point['steps']+1
        for name in ('gain','absorber'):
            assert h[name]['x'][0]==0
            assert h[name]['x'][-1]==pytest.approx(point['elapsed_ps'])
    assert service('/api/test/state')['snapshot']==single
    assert service('/api/state')['snapshot']==before
