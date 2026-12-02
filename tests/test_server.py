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
    service("/api/advance", {"roundtrips": 100})
    live = service("/api/state")
    assert live["status"] == "running"
    # Cached graphics stay at the last boundary; separate scalar progress is live.
    assert live["snapshot"]["step"] % live["snapshot"]["derived"]["roundtrip_steps"] == 0
    assert live["progress"]["step"] >= live["snapshot"]["step"]
    service("/api/pause", {})
    state = wait_for(service, "/api/state", lambda s: s["status"] == "paused")
    snap = state["snapshot"]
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
