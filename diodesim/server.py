"""Local HTTP/JSON application server, with a separate numerical process.

Run: python -m diodesim --port 8765
"""
import argparse
import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import math
from pathlib import Path
import re
import tempfile
import threading
from urllib.parse import parse_qs, unquote, urlsplit

from .config import Configuration
from .worker import WorkerSession, run_worker, sweep_worker
from .beam_test import run_test_worker, number
from .beam_sweep import run_pulse_sweep_worker

WEB = Path(__file__).parent / "web"
SWEEP_PARAMETERS = {"collision_mm", "absorber_bias_v", "gain_current_a", "grating_gdd_ps2", "output_fraction"}
PULSE_SWEEP_PARAMETERS = {"initial_energy_pj", "duration_ps", "gain_recovery_ps", "absorber_recovery_ps"}


def sweep_plan(payload, *, allow_pulse_parameters=False):
    if not isinstance(payload, dict):
        raise ValueError("Sweep must be an object")
    config = Configuration.from_dict(payload.get("config", {}))
    name = payload.get("parameter")
    if config.optics_geometry is not None and name == "collision_mm":
        raise ValueError("Collision position is derived from mirror geometry; edit mirror distances instead of sweeping collision_mm")
    pulse_parameter = allow_pulse_parameters and name in PULSE_SWEEP_PARAMETERS
    pulse_energy = pulse_parameter and name == 'initial_energy_pj'
    if name not in SWEEP_PARAMETERS and not pulse_parameter:
        raise ValueError("Unsupported sweep parameter")
    start, stop, step = (payload.get(k) for k in ("start", "stop", "step"))
    for v in [start, stop, step]:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError("Sweep range must contain finite numbers")
    if step <= 0 or stop < start:
        raise ValueError("Sweep step must be positive and stop must be at least start")
    count = math.floor((stop-start)/step + 1e-9) + 1
    if count > 50:
        raise ValueError("At most 50 parameter points in this first backend")
    replicates, roundtrips = payload.get("replicates", 1), payload.get("roundtrips", 1)
    for name_, value, limit in [("replicates", replicates, 10), ("roundtrips", roundtrips, 1000)]:
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= limit:
            raise ValueError(f"{name_} must be an integer from 1 to {limit}")
    if count*replicates > 100:
        raise ValueError("At most 100 jobs in one sweep")
    values = [float(f"{start+i*step:.12g}") for i in range(count)]
    for v in values:
        if pulse_energy:
            number({'energy_pj':v},'energy_pj',1,1e-15,1e12)
        elif name == 'duration_ps':
            number({'duration_ps':v},'duration_ps',10,2*config.dt_ps,config.roundtrip_steps*config.dt_ps/8)
        else:
            config.changed(**{name: v})
    independent = payload.get("independent_seeds", False)
    if not isinstance(independent, bool):
        raise ValueError("independent_seeds must be boolean")
    return {"config": config.to_dict(), "parameter": name, "values": values,
            "replicates": replicates, "roundtrips": roundtrips,
            "independent_seeds": independent}


def pulse_sweep_plan(payload):
    # Share parameter/range/config validation with the main sweep, but evolve
    # exact fine time steps rather than round trips and disable spontaneous noise.
    plan = sweep_plan({**payload, 'replicates':1, 'roundtrips':1}, allow_pulse_parameters=True)
    steps = payload.get('steps')
    if type(steps) is not int or not 1 <= steps <= 20_000_000:
        raise ValueError('Steps per pulse must be an integer from 1 to 20,000,000')
    pulse = payload.get('pulse', {})
    if not isinstance(pulse, dict):
        raise ValueError('Pulse definition must be an object')
    half_width = plan['config']['window_width_um']/2
    profile_x = number(payload,'profile_x_um',0,-half_width,half_width)
    profile_window = number(payload,'profile_window_ps',100,0,1e9)
    return {k: plan[k] for k in ('config','parameter','values')} | {
        'steps':steps,'pulse':pulse,'profile_x_um':profile_x,'profile_window_ps':profile_window}


class Application:
    def __init__(self, directory):
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.recording_directory = tempfile.TemporaryDirectory(prefix="diodesim-recordings-")
        self.run = WorkerSession(run_worker, (Configuration().to_dict()), str(self.directory), self.recording_directory.name)
        self.test = None
        self.test_lock = threading.Lock()
        self.pulse_sweep = None
        self.pulse_sweep_lock = threading.Lock()
        self.study = None
        self.study_lock = threading.Lock()
        self.run.send("inspect")

    def beam_test(self):
        with self.test_lock:
            if self.test is None:
                self.test = WorkerSession(run_test_worker,self.recording_directory.name)
                self.test.send("inspect")
            return self.test

    def test_sweep(self):
        with self.pulse_sweep_lock:
            if self.pulse_sweep is None:
                self.pulse_sweep = WorkerSession(run_pulse_sweep_worker,self.recording_directory.name)
                self.pulse_sweep.send('inspect')
            return self.pulse_sweep

    def saved_path(self, ident, suffix):
        if not isinstance(ident, str) or not re.fullmatch(r"[a-f0-9]{32}", ident):
            raise ValueError("Invalid saved-run identifier")
        path = self.directory / (ident + suffix)
        if not path.is_file():
            raise ValueError("Saved run not found")
        return path

    def runs(self):
        saved = []
        for p in self.directory.glob("*.json"):
            try:
                info = json.loads(p.read_text())["info"]
                if p.with_suffix(".npz").is_file():
                    saved.append(info)
            except (ValueError, KeyError, OSError):
                continue
        return sorted(saved, key=lambda x: x["created"], reverse=True)

    def close(self):
        self.run.close()
        if self.test:
            self.test.close()
        if self.pulse_sweep:
            self.pulse_sweep.close()
        self.recording_directory.cleanup()
        if self.study:
            self.study.close()


class Handler(BaseHTTPRequestHandler):
    server_version = "DiodeSim/0.1"

    @property
    def app(self):
        return self.server.app

    def log_message(self, format, *args):
        if args and any(path in str(args[0]) for path in ("/api/state", "/api/study")):
            return
        super().log_message(format, *args)

    def send_bytes(self, body, mime, code=200, filename=None):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def json(self, payload, code=200):
        self.send_bytes(json.dumps(payload, allow_nan=False).encode(), "application/json; charset=utf-8", code)

    def read_body(self, limit=1_000_000):
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ValueError("Invalid content length")
        if not 0 <= size <= limit:
            raise ValueError("Request exceeds size limit")
        return self.rfile.read(size)

    def do_GET(self):
        try:
            path = unquote(urlsplit(self.path).path)
            if path == "/api/state":
                since = parse_qs(urlsplit(self.path).query).get("since_snapshot", [None])[0]
                if since is not None and len(since) > 100:
                    raise ValueError("Invalid snapshot revision")
                return self.json(self.app.run.state(since_snapshot=since))
            if path == "/api/test/state":
                since = parse_qs(urlsplit(self.path).query).get("since_snapshot", [None])[0]
                return self.json(self.app.beam_test().state(since_snapshot=since))
            if path == "/api/test/sweep":
                return self.json(self.app.pulse_sweep.state() if self.app.pulse_sweep else
                                 {'status':'idle','completed':[],'total':0})
            if path == "/api/recording/frame":
                query = parse_qs(urlsplit(self.path).query)
                body = self.app.run.send("recording_frame", {"id":query.get("id", [None])[0],
                    "clip":int(query.get("clip", ["-1"])[0]), "frame":int(query.get("frame", ["-1"])[0])})
                return self.send_bytes(body, "application/octet-stream")
            if path == "/api/defaults":
                return self.json({"config": Configuration().to_dict(), "derived": Configuration().derived()})
            if path == "/api/runs":
                return self.json(self.app.runs())
            if path == "/api/study":
                return self.json(self.app.study.state() if self.app.study else {"status": "idle", "completed": []})
            if path.startswith("/api/runs/"):
                ident = path.removeprefix("/api/runs/")
                return self.json(json.loads(self.app.saved_path(ident, ".json").read_text()))
            if path.startswith("/api/checkpoints/"):
                ident = path.removeprefix("/api/checkpoints/")
                return self.send_bytes(self.app.saved_path(ident, ".npz").read_bytes(), "application/octet-stream",
                                       filename="diodesim-" + ident + ".npz")
            if path.startswith("/api/"):
                return self.json({"error": "Endpoint not found"}, 404)
            relative = "index.html" if path == "/" else path.lstrip("/")
            file = (WEB / relative).resolve()
            if WEB.resolve() not in file.parents or not file.is_file():
                return self.json({"error": "File not found"}, 404)
            self.send_bytes(file.read_bytes(), mimetypes.guess_type(file)[0] or "application/octet-stream")
        except (ValueError, OSError, KeyError) as exc:
            self.json({"error": str(exc)}, 400)

    def do_POST(self):
        # The application is local and same-origin. Reject cross-site mutation.
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc != self.headers.get("Host"):
            return self.json({"error": "Cross-origin requests are not allowed"}, 403)
        path = urlsplit(self.path).path
        try:
            if path == "/api/import":
                data = self.read_body(200_000_000)
                with tempfile.NamedTemporaryFile(suffix=".npz", dir=self.app.directory, delete=False) as f:
                    f.write(data)
                    name = Path(f.name)
                try:
                    return self.json(self.app.run.send("import", {"path": str(name)}))
                finally:
                    name.unlink(missing_ok=True)
            payload = json.loads(self.read_body() or b"{}")
            if not isinstance(payload, dict):
                raise ValueError("Request must be a JSON object")
            if path in ("/api/test/initialize","/api/test/advance","/api/test/lineout","/api/test/pause"):
                return self.json(self.app.beam_test().send(path.rsplit("/",1)[-1],payload))
            if path == '/api/test/sweep':
                plan = pulse_sweep_plan(payload)
                return self.json(self.app.test_sweep().send('start',plan))
            if path == '/api/test/sweep/stop':
                return self.json(self.app.test_sweep().send('stop'))
            if path == "/api/validate":
                c = Configuration.from_dict(payload.get("config", {}))
                return self.json({"config": c.to_dict(), "derived": c.derived()})
            if path == "/api/reset":
                c = Configuration.from_dict(payload.get("config", {}))
                return self.json(self.app.run.send("reset", {"config": c.to_dict()}))
            if path in ("/api/advance", "/api/pause", "/api/checkpoint", "/api/analyze", "/api/record", "/api/probes"):
                if "label" in payload and not isinstance(payload["label"], str):
                    raise ValueError("Checkpoint label must be text")
                return self.json(self.app.run.send(path.rsplit("/", 1)[-1], payload))
            if path == "/api/load":
                return self.json(self.app.run.send("load", {"path": str(self.app.saved_path(payload.get("id"), ".npz"))}))
            if path == "/api/sweep":
                plan = sweep_plan(payload)
                with self.app.study_lock:
                    if self.app.study and self.app.study.process.is_alive():
                        raise ValueError("A sweep is already active; stop it before starting another")
                    if self.app.study:
                        self.app.study.close()
                    self.app.study = WorkerSession(sweep_worker, plan, str(self.app.directory))
                return self.json({"jobs": len(plan["values"])*plan["replicates"]})
            if path in ("/api/study/pause", "/api/study/resume", "/api/study/stop"):
                if not self.app.study:
                    raise ValueError("No sweep is active")
                self.app.study.send(path.rsplit("/", 1)[-1], wait=False)
                return self.json({})
            self.json({"error": "Endpoint not found"}, 404)
        except (ValueError, TypeError, OSError, KeyError) as exc:
            self.json({"error": str(exc)}, 400)


def create_server(port=8765, directory=".diodesim/runs", host="127.0.0.1"):
    app = Application(directory)
    try:
        server = ThreadingHTTPServer((host, port), Handler)
    except Exception:
        app.close()
        raise
    server.app = app
    server.daemon_threads = True
    return server


def main():
    parser = argparse.ArgumentParser(description="DiodeSim local research workbench")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", choices=["127.0.0.1", "localhost"], default="127.0.0.1")
    parser.add_argument("--data-dir", default=".diodesim/runs", help="Saved runs/checkpoints directory")
    args = parser.parse_args()
    server = create_server(args.port, args.data_dir, args.host)
    print(f"DiodeSim: http://{args.host}:{server.server_port}", flush=True)
    print("Provisional normalized traveling-wave model; material parameters are not calibrated.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.app.close()


if __name__ == "__main__":
    main()
