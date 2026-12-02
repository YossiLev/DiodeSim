"""Only scalar messages inside a roundtrip, graph frames at every boundary."""
import json
import queue
from types import SimpleNamespace

import pytest

from diodesim.config import Configuration
from diodesim import worker


@pytest.mark.parametrize("native", [False, True])
def test_no_snapshot_work_or_graph_data_inside_roundtrip(monkeypatch, tmp_path, native):
    commands = queue.Queue()
    sent, snapshots = [], []
    c = Configuration.from_dict({"nx": 16, "nz": 20})
    ticks = iter(range(0, 100000, 3))
    monkeypatch.setattr(worker, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    monkeypatch.setattr(worker.signal, "signal", lambda *args: None)

    class Solver:
        def __init__(self, config):
            self.config, self.step_number = config, 0
            self._native = object() if native else None

        def snapshot(self, *args, **kwargs):
            assert self.step_number % c.roundtrip_steps == 0
            snapshots.append(self.step_number)
            return {"step": self.step_number, "maps": {"sentinel": [1, 2, 3]}}

        def advance(self, steps):
            self.step_number += steps

        def advance_roundtrips(self, n_roundtrips, progress):
            stop = self.step_number+n_roundtrips*c.roundtrip_steps
            while self.step_number < stop:
                self.step_number = min(stop, self.step_number+64)
                progress()

    class Events:
        def put(self, event):
            sent.append(event)
            if event.get("status") == "paused":
                if event["progress"]["step"] == 0:
                    commands.put(("start", "advance", {"roundtrips": 2}))
                else:
                    commands.put(("stop", "shutdown", {}))

    monkeypatch.setattr(worker, "TravelingWaveSolver", Solver)
    worker.run_worker(commands, Events(), c.to_dict(), tmp_path)
    assert snapshots == [0, c.roundtrip_steps, 2*c.roundtrip_steps]
    updates = [e for e in sent if e["kind"] == "progress"]
    assert len(updates) > 2
    for event in updates:
        assert set(event) == {"kind", "status", "target_roundtrip", "progress"}
        assert len(json.dumps(event)) < 400
        assert event["progress"]["time_ns"] == pytest.approx(event["progress"]["step"]*c.dt_ps/1000)
    graphs = [e for e in sent if "snapshot" in e]
    assert graphs[-1]["status"] == "paused"
    assert graphs[1]["status"] == "running"
