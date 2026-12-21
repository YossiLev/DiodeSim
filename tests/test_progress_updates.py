"""Scalar progress at every boundary and graph frames on the requested cadence."""
import json
import queue
from types import SimpleNamespace

import pytest

from diodesim.config import Configuration
from diodesim import worker


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("roundtrips, interval", [(2, None), (21, 1), (21, 5), (2, 100)])
def test_roundtrip_progress_and_graphics_cadence(monkeypatch, tmp_path, native, roundtrips, interval):
    commands = queue.Queue()
    sent, snapshots = [], []
    c = Configuration.from_dict({"nx": 16, "nz": 20})
    ticks = iter(range(0, 10000000, 3))
    monkeypatch.setattr(worker, "time", SimpleNamespace(monotonic=lambda: next(ticks), perf_counter=lambda: next(ticks)))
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
                    payload = {"roundtrips": roundtrips}
                    if interval is not None:
                        payload["graphics_interval"] = interval
                    commands.put(("start", "advance", payload))
                else:
                    commands.put(("stop", "shutdown", {}))

    monkeypatch.setattr(worker, "TravelingWaveSolver", Solver)
    worker.run_worker(commands, Events(), c.to_dict(), tmp_path)
    graph_roundtrips = [*range(0, roundtrips, interval or 1), roundtrips]
    assert snapshots == [i*c.roundtrip_steps for i in graph_roundtrips]
    boundary_updates = [
        event for event in sent
        if event["kind"] in ("state", "progress")
        and event["progress"]["step"] > 0
        and event["progress"]["step"] % c.roundtrip_steps == 0
    ]
    assert [event["progress"]["roundtrip"] for event in boundary_updates] == list(range(1, roundtrips+1))
    updates = [e for e in sent if e["kind"] == "progress"]
    assert len(updates) > 2
    for event in updates:
        assert set(event) == {"kind", "status", "target_roundtrip", "progress", "roundtrip_timing"}
        assert len(json.dumps(event)) < 400
        assert event["progress"]["time_ns"] == pytest.approx(event["progress"]["step"]*c.dt_ps/1000)
    graphs = [e for e in sent if "snapshot" in e]
    assert graphs[-1]["status"] == "paused"

    timing = graphs[-1]["roundtrip_timing"]
    if roundtrips < 20:
        assert timing is None
    else:
        assert timing["seconds"] > 0
        assert (timing["start_roundtrip"], timing["end_roundtrip"]) == (0, 20)
        assert boundary_updates[19]["roundtrip_timing"] == timing


def test_timing_blocks_and_partial_resume():
    timing = worker.RoundtripTiming(15, 10)
    timing.add(15, 20, 999)  # Discard a loaded partial RT.
    for step in range(20, 220, 5):
        timing.add(step, step+5, .25)
    assert timing.last == {"seconds": 10, "start_roundtrip": 2, "end_roundtrip": 22}
    first = timing.last.copy()
    timing.add(220, 230, 3)
    assert timing.last == first  # Stable until a further 20 RT complete.
    # Pause durations are never supplied to add; calculation resumes the block.
    for step in range(230, 420, 10):
        timing.add(step, step+10, 1)
    assert timing.last == {"seconds": 22, "start_roundtrip": 22, "end_roundtrip": 42}
    assert worker.RoundtripTiming(420, 10).last is None
