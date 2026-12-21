"""Process boundary: numerical arrays stay in workers, HTTP only sees snapshots."""
import copy
import json
import math
import multiprocessing as mp
from pathlib import Path
import queue
import signal
import threading
import time
import uuid

from . import probes
from .animation import Recording
from .config import Configuration
from .solver import TravelingWaveSolver


class RoundtripTiming:
    """Wall time in live solver calls, published in nonoverlapping 20-RT blocks."""

    def __init__(self, step, roundtrip_steps):
        self.n = roundtrip_steps
        self.start = math.ceil(step / self.n) * self.n
        self.seconds = 0.0
        self.last = None

    def add(self, start_step, end_step, seconds):
        # A loaded partial round trip is not a full measured round trip.
        if start_step < self.start:
            return
        self.seconds += seconds
        if end_step - self.start == 20 * self.n:
            self.last = {"seconds": self.seconds,
                         "start_roundtrip": self.start // self.n,
                         "end_roundtrip": end_step // self.n}
            self.start = end_step
            self.seconds = 0.0


def _write_checkpoint(solver, directory, label):
    ident = uuid.uuid4().hex
    path = Path(directory) / (ident + ".npz")
    solver.save(path, compressed=False)
    snap = solver.snapshot()
    info = {"id": ident, "label": label[:100], "created": time.time(),
            "roundtrip": snap["roundtrip"], "config": snap["config"],
            "metrics": snap["metrics"], "solver": snap["solver"], "environment": snap["environment"]}
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps({"info": info, "snapshot": snap}, allow_nan=False))
    temp.replace(path.with_suffix(".json"))
    return info


def run_worker(commands, events, config, directory, recording_directory=None):
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    solver = TravelingWaveSolver(Configuration.from_dict(config))
    status, target = "paused", 0
    m2, compression = False, 0.0
    last_publish = 0.0
    graphics_interval, graphics_start_roundtrip = 1, 0
    recording = None
    record_pending = False
    timing = RoundtripTiming(solver.step_number, solver.config.roundtrip_steps)

    def publish(*, graphics=False):
        nonlocal last_publish
        n = solver.config.roundtrip_steps
        event = {"kind": "state" if graphics or status not in ("running", "recording") else "progress",
                 "status": status, "target_roundtrip": target/n,
                 "roundtrip_timing": timing.last,
                 "progress": {"step": solver.step_number,
                              "roundtrip": solver.step_number//n,
                              "fractional_roundtrip": solver.step_number/n,
                              "time_ns": solver.step_number*solver.config.dt_ps/1000}}
        if recording is not None or event["kind"] == "state":
            event.update(recording_status=recording.meta["status"] if recording else "idle",
                         recording_id=recording.id if recording else None,
                         recording_roundtrip=recording.meta.get("roundtrip") if recording else None)
        if graphics or status not in ("running", "recording"):
            event["recording"] = copy.deepcopy(recording.meta) if recording else None
            event["snapshot"] = solver.snapshot(m2, compression, diagnostics=status not in ("running", "recording"))
        # Progress events carry scalars only: no snapshot construction, queue
        # serialization of plots, or array copies inside a running round trip.
        events.put(event)
        last_publish = time.monotonic()

    def handle(message):
        nonlocal solver, status, target, m2, compression, recording, record_pending, timing
        nonlocal graphics_interval, graphics_start_roundtrip
        ident, action, payload = message
        try:
            result = {}
            if status == "recording" and action not in ("inspect", "recording_frame", "shutdown"):
                raise ValueError("Wait for the requested recording to finish; the live simulation is already paused")
            if action == "shutdown":
                return
            elif action == "record":
                if record_pending:
                    raise ValueError("A recording is already armed")
                replacement = Recording(solver, recording_directory)
                if recording:
                    recording.close()
                recording = replacement
                record_pending = True
                n = solver.config.roundtrip_steps
                start = math.ceil(solver.step_number/n)*n
                target = start+n
                recording.meta.update(status="armed", roundtrip=target//n)
                status = "running"
            elif action == "recording_frame":
                if not recording:
                    raise ValueError("No recording is available")
                result = recording.frame(payload.get("id"), payload.get("clip"), payload.get("frame"))
                events.put({"kind":"reply", "id":ident, "ok":True, "result":result})
                return
            elif action == "advance":
                if status == "running":
                    raise ValueError("Pause before changing the run increment")
                amount = payload["roundtrips"]
                if isinstance(amount, bool) or not isinstance(amount, int) or not 1 <= amount <= 10000:
                    raise ValueError("Round-trip increment must be an integer from 1 to 10,000")
                interval = payload.get("graphics_interval", 1)
                if isinstance(interval, bool) or not isinstance(interval, int) or not 1 <= interval <= 100:
                    raise ValueError("Graphics update interval must be an integer from 1 to 100")
                if "updates" in payload:
                    result = solver.update_parameters(payload["updates"])
                n = solver.config.roundtrip_steps
                graphics_interval, graphics_start_roundtrip = interval, solver.step_number//n
                target = solver.step_number + amount*n
                status = "running"
            elif action == "pause":
                if record_pending:
                    recording.close()
                    recording, record_pending = None, False
                if status == "running":
                    n = solver.config.roundtrip_steps
                    target = math.ceil(solver.step_number/n)*n
                    if solver.step_number == target:
                        status = "paused"
            elif action in ("reset", "load", "import"):
                if status == "running":
                    raise ValueError("Pause the run before replacing its state")
                if action == "reset":
                    replacement = TravelingWaveSolver(Configuration.from_dict(payload["config"]))
                else:
                    replacement = TravelingWaveSolver.load(payload["path"])
                solver = replacement
                timing = RoundtripTiming(solver.step_number, solver.config.roundtrip_steps)
                if recording:
                    recording.close()
                recording, record_pending = None, False
                target, status = solver.step_number, "paused"
                if action == "import":
                    result = _write_checkpoint(solver, directory, "Imported checkpoint")
            elif action == "checkpoint":
                if status == "running":
                    raise ValueError("Pause before saving a checkpoint")
                result = _write_checkpoint(solver, directory, payload.get("label", "Saved run"))
            elif action == "probes":
                if status == "running":
                    raise ValueError("Pause before changing diagnostic probe positions")
                probes.initialize(solver, payload.get("x_um", []))
            elif action == "analyze":
                new_m2 = payload.get("m2", False)
                new_compression = float(payload.get("compression_gdd_ps2", 0))
                if not isinstance(new_m2, bool):
                    raise ValueError("m2 must be a boolean")
                if not math.isfinite(new_compression) or abs(new_compression) > 1e5:
                    raise ValueError("Compressor GDD must be finite and between −100,000 and 100,000 ps²")
                m2, compression = new_m2, new_compression
            elif action != "inspect":
                raise ValueError("Unknown worker command")
            publish()
            events.put({"kind": "reply", "id": ident, "ok": True, "result": result})
        except Exception as exc:
            events.put({"kind": "reply", "id": ident, "ok": False, "error": str(exc)})

    def progress():
        # Called from C at safe completed-step boundaries; arrays and indices
        # are synchronized before inspection or command acknowledgement.
        if solver.step_number % solver.config.roundtrip_steps == 0:
            return
        try:
            message = commands.get_nowait()
        except queue.Empty:
            message = None
        if message and message[1] == "shutdown":
            raise SystemExit
        if message:
            handle(message)
        if time.monotonic()-last_publish > 2.0:
            publish()

    def service_build():
        # Replay has its own arrays/RNGs. Keep HTTP commands and progress responsive.
        try:
            message = commands.get_nowait()
        except queue.Empty:
            message = None
        if message and message[1] == "shutdown":
            raise SystemExit
        if message:
            handle(message)
        if time.monotonic()-last_publish > 2.0:
            publish()

    publish()
    try:
        while True:
            try:
                message = commands.get(timeout=0 if status == "running" else .2)
            except queue.Empty:
                message = None
            if message:
                if message[1] == "shutdown":
                    return
                handle(message)
            if status == "running":
                try:
                    n = solver.config.roundtrip_steps
                    # Seed once at the START of the next complete round trip.
                    if record_pending and recording.start is None and solver.step_number % n == 0:
                        recording.seed(solver)
                        target = recording.end
                    boundary = n-solver.step_number % n
                    start_step, started = solver.step_number, time.perf_counter()
                    if solver._native is not None and boundary == n:
                        solver.advance_roundtrips(n_roundtrips=1, progress=progress)
                    else:
                        solver.advance(min(64, target-solver.step_number, boundary))
                    timing.add(start_step, solver.step_number, time.perf_counter()-started)
                    if record_pending and recording.start is not None and solver.step_number >= recording.end:
                        # Live state stays here. Only an isolated replay computes the movie.
                        status = "recording"
                        recording.meta["status"] = "building"
                        publish(graphics=True)
                        recording.build(solver.capture_events, progress=service_build)
                        record_pending = False
                        status = "paused"
                    elif solver.step_number >= target:
                        status = "paused"
                    at_boundary = solver.step_number % n == 0
                    if status == "paused":
                        publish(graphics=True)
                    elif at_boundary:
                        elapsed_roundtrips = solver.step_number//n - graphics_start_roundtrip
                        publish(graphics=record_pending or elapsed_roundtrips % graphics_interval == 0)
                    elif time.monotonic()-last_publish > 2.0:
                        publish()
                except Exception as exc:
                    if record_pending:
                        recording.meta.update(status="error", message=str(exc))
                        recording.seed_path.unlink(missing_ok=True)
                        record_pending = False
                        status = "paused"
                        publish(graphics=True)
                    else:
                        status = "error"
                        events.put({"kind": "failure", "error": str(exc)})
    finally:
        if recording:
            recording.close()


def sweep_worker(commands, events, plan, directory):
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    import numpy as np
    completed = []
    paused = False
    total = len(plan["values"])*plan["replicates"]
    seed = plan["config"]["seed"]

    def publish(status, point=0, replicate=0, progress=0):
        events.put({"kind": "state", "status": status, "plan": plan,
                    "completed": completed, "total": total, "point": point,
                    "replicate": replicate, "job_fraction": progress})

    publish("running")
    for pi, value in enumerate(plan["values"]):
        for ri in range(plan["replicates"]):
            entropy = [seed, ri] + ([pi] if plan["independent_seeds"] else [])
            job_seed = int(np.random.SeedSequence(entropy).generate_state(1)[0])
            config = Configuration.from_dict({**plan["config"], plan["parameter"]: value,
                                              "seed": job_seed})
            solver = TravelingWaveSolver(config)
            target = plan["roundtrips"]*config.roundtrip_steps
            last = 0.0
            try:
                while solver.step_number < target:
                    try:
                        _, action, _ = commands.get_nowait()
                        if action in ("shutdown", "stop"):
                            publish("stopped", pi, ri, solver.step_number/target)
                            return
                        if action == "pause":
                            paused = True
                        if action == "resume":
                            paused = False
                    except queue.Empty:
                        pass
                    at_boundary = solver.step_number % config.roundtrip_steps == 0
                    if paused and at_boundary:
                        publish("paused", pi, ri, solver.step_number/target)
                        time.sleep(.1)
                        continue
                    solver.advance(min(64, target-solver.step_number,
                                       config.roundtrip_steps-solver.step_number % config.roundtrip_steps))
                    if time.monotonic()-last > .8:
                        publish("pausing" if paused else "running", pi, ri, solver.step_number/target)
                        last = time.monotonic()
                info = _write_checkpoint(solver, directory,
                                         f"Sweep {plan['parameter']}={value:g}, realization {ri+1}")
                completed.append({"value": value, "replicate": ri+1, "seed": job_seed,
                                  "status": "complete", "run": info})
            except Exception as exc:
                completed.append({"value": value, "replicate": ri+1, "seed": job_seed,
                                  "status": "failed", "error": str(exc)})
            publish("running", pi, ri, 1)
    publish("complete", len(plan["values"])-1, plan["replicates"]-1, 1)


class WorkerSession:
    """One long-lived worker and an event reader; no simulation in HTTP threads."""
    def __init__(self, target, *args):
        ctx = mp.get_context("spawn")
        self.commands, self.events = ctx.Queue(), ctx.Queue()
        self.lock = threading.Lock()
        self.latest = {"status": "starting"}
        self.pending = {}
        self.closed = False
        self.process = ctx.Process(target=target, args=(self.commands, self.events, *args), daemon=True)
        self.process.start()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        while not self.closed:
            try:
                event = self.events.get(timeout=.2)
            except queue.Empty:
                if not self.process.is_alive():
                    with self.lock:
                        if self.latest.get("status") not in ("complete", "stopped"):
                            self.latest = {**self.latest, "status": "error", "error": "Worker exited"}
                    return
                continue
            with self.lock:
                if event["kind"] == "state":
                    # A new graph revision is independent of numerical step:
                    # reset/load/analysis can replace a snapshot at the same step.
                    self.latest = ({**event, "snapshot_revision": uuid.uuid4().hex}
                                   if "snapshot" in event else event)
                elif event["kind"] == "progress":
                    # Keep the last completed graph frame in server memory.
                    # The browser receives it only when its revision changes.
                    self.latest = {**self.latest, **event, "kind": "state"}
                elif event["kind"] == "failure":
                    self.latest = {**self.latest, "status": "error", "error": event["error"]}
                elif event["kind"] == "reply" and event["id"] in self.pending:
                    box, ready = self.pending[event["id"]]
                    box.update(event)
                    ready.set()

    def state(self, since_snapshot=None):
        with self.lock:
            if since_snapshot is not None and since_snapshot == self.latest.get("snapshot_revision"):
                return {k: v for k, v in self.latest.items() if k not in ("snapshot", "recording")}
            return self.latest

    def send(self, action, payload=None, wait=True):
        if not self.process.is_alive():
            raise ValueError("Worker is not running")
        ident = uuid.uuid4().hex
        box, ready = {}, threading.Event()
        if wait:
            with self.lock:
                self.pending[ident] = box, ready
        self.commands.put((ident, action, payload or {}))
        if not wait:
            return {}
        try:
            if not ready.wait(60):
                raise ValueError("Worker command timed out; check run status")
            if not box.get("ok"):
                raise ValueError(box.get("error", "Worker rejected command"))
            return box.get("result", {})
        finally:
            with self.lock:
                self.pending.pop(ident, None)

    def close(self):
        if self.closed:
            return
        self.commands.put(("close", "shutdown", {}))
        self.process.join(timeout=2)
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(timeout=2)
        self.closed = True
        self.reader.join(timeout=1)
        self.commands.close()
        self.events.close()
