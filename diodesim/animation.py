"""On-demand diode movies: deterministic replay, bounded disk storage, lazy frames."""
import math
from pathlib import Path
import shutil
import tempfile
import uuid

import numpy as np

from . import nearfield

WINDOW_PS = 50.0
MAX_BYTES = 8_000_000_000


def frame_budget(config):
    """Upper bound for three windows: diode, carriers and surrounding air, float32."""
    count = 2*math.ceil(WINDOW_PS/config.dt_ps)+1
    size = 3*count*(5*config.nz+8*config.near_cells)*config.nx*4
    if size > MAX_BYTES:
        raise ValueError(f"Full-resolution recording needs about {size/1e9:.2f} GB; limit is 8 GB. Reduce lateral/material cells (time resolution is never decimated).")
    return size


class FrameSink:
    """Ranges use inclusive absolute steps; native and Python write identical layout."""
    def __init__(self, path, config, windows):
        self.starts = np.asarray([w[0] for w in windows], dtype=np.int64)
        self.lengths = np.asarray([w[1]-w[0]+1 for w in windows], dtype=np.int64)
        self.offsets = np.asarray(np.cumsum([0, *self.lengths[:-1]]), dtype=np.int64)
        self.phases = np.memmap(Path(path).with_suffix(".phase.bin"), mode="w+", dtype="<f4",
            shape=(int(self.lengths.sum()), 2, config.nz, config.nx))
        self.frames = np.memmap(path, mode="w+", dtype="<f4",
            shape=(int(self.lengths.sum()), 3, config.nz, config.nx))

    def sample(self, solver):
        for start, length, offset in zip(self.starts, self.lengths, self.offsets):
            if start <= solver.step_number < start+length:
                self.frames[int(offset+solver.step_number-start)] = [
                    abs(solver.plus)**2, abs(solver.minus)**2, solver.carriers]
                self.phases[int(offset+solver.step_number-start)] = np.mod(np.angle([solver.plus,solver.minus]),2*np.pi)

    def close(self):
        self.phases.flush()
        self.phases._mmap.close()
        self.frames.flush()
        self.frames._mmap.close()


class Recording:
    def __init__(self, solver, directory=None):
        size = frame_budget(solver.config)
        free = shutil.disk_usage(directory or tempfile.gettempdir()).free
        if size+2*solver.config.core_state_bytes > free:
            raise ValueError("Not enough temporary disk space for the recording and replay checkpoint")
        self.directory = Path(tempfile.mkdtemp(prefix="diodesim-movie-", dir=directory))
        self.seed_path = self.directory/"seed.npz"
        self.path = self.directory/"frames.bin"
        self.near_path = self.directory/"near-frames.bin"
        self.near_frames = None
        self.near_phases = None
        self.config = solver.config
        self.id = uuid.uuid4().hex
        self.meta = {"id":self.id, "status":"arming", "clips":[], "dt_ps":self.config.dt_ps}
        self.sink = None
        self.start = self.end = None

    def seed(self, solver):
        """Called outside the native engine/RNG locks at a completed-step boundary."""
        c = solver.config
        if solver.step_number % c.roundtrip_steps:
            raise ValueError("Recording seed must be at a round-trip boundary")
        self.start = solver.step_number
        self.end = self.start+c.roundtrip_steps
        solver.save(self.seed_path, compressed=False)
        self.meta.update(status="armed", roundtrip=self.end//c.roundtrip_steps,
                         start_step=self.start, end_step=self.end,
                         window_ps=WINDOW_PS, boundary_mode="clip")

    def build(self, events, progress=None):
        from .solver import TravelingWaveSolver
        c = self.config
        halo = math.floor(WINDOW_PS/c.dt_ps)
        replay = TravelingWaveSolver.load(self.seed_path)
        clips, windows = [], []
        for event in events:
            center = event["step"]
            lo = max(self.start, center-halo)
            hi = min(self.end, center+halo)
            windows.append((lo, hi))
            clips.append({"peak_step":center, "peak_time_ns":center*c.dt_ps/1000,
                "start_step":lo, "frames":hi-lo+1, "peak_frame":center-lo,
                "first_offset_ps":(lo-center)*c.dt_ps, "last_offset_ps":(hi-center)*c.dt_ps,
                "total_intensity":event["total_intensity"], "clipped_before_start":center-halo<lo})
        self.meta.update(status="building", clips=clips, shape=[3,c.nz,c.nx],
                         dtype="float32", fields=["plus","minus","carriers"],
                         phase_shape=[2,c.nz,c.nx], phase_range_rad=[0,2*np.pi],
                         phase_reference="slowly varying complex envelope; optical carrier removed",
                         axes={"x_um":replay.x_um.tolist(), "z_mm":replay.z_mm.tolist()})
        if not windows:
            self.meta.update(status="empty", message="No nonzero diode intensity moments were found.")
            self.seed_path.unlink(missing_ok=True)
            return
        self.sink = FrameSink(self.path, c, windows)
        replay._animation_sink = self.sink
        self.sink.sample(replay)  # Include the exact starting boundary when requested.
        last = max(w[1] for w in windows)
        while replay.step_number < last:
            boundary = c.roundtrip_steps-replay.step_number%c.roundtrip_steps
            replay.advance(min(last-replay.step_number, boundary), progress=progress)
            if progress:
                progress()
        self.sink.frames.flush()
        self.sink.phases.flush()
        self.near_frames = np.memmap(self.near_path, mode="w+", dtype="<f4",
            shape=(len(self.sink.frames), 2, 2*c.near_cells, c.nx))
        self.near_phases = np.memmap(self.directory/"near-phases.bin",mode="w+",dtype="<f4",shape=self.near_frames.shape)
        distances = nearfield._distances(c)
        self.meta.update(near_shape=[2,2*c.near_cells,c.nx], near_phase_shape=[2,2*c.near_cells,c.nx], near_field={
            "z_mm":np.r_[-distances[::-1],c.length_mm+distances].tolist(),
            "samples_per_side":c.near_cells, "trace_dt_ps":replay.near_stride*c.dt_ps})
        # Reuse the snapshot reconstruction at EVERY recorded time. The facet
        # trace spans the selected RT; already-determined arm previews supply
        # incoming samples beyond the replay end without advancing live physics.
        for i, clip in enumerate(clips):
            offset, length = int(self.sink.offsets[i]), int(self.sink.lengths[i])
            air_peak = 0.0
            for j in range(length):
                fields = nearfield.reconstruct(replay, clip["start_step"]+j, complex_fields=True)
                air = np.abs(fields)**2
                self.near_phases[offset+j] = np.mod(np.angle(fields),2*np.pi)
                self.near_frames[offset+j] = air
                finite = air[np.isfinite(air)]
                if finite.size:
                    air_peak = max(air_peak, float(finite.max()))
                if progress and j%32 == 0:
                    progress()
            clip["air_peak_intensity"] = air_peak
        self.near_frames.flush()
        self.near_phases.flush()
        self.seed_path.unlink(missing_ok=True)
        for i, clip in enumerate(clips):
            offset, length = int(self.sink.offsets[i]), int(self.sink.lengths[i])
            peak = max(clip["air_peak_intensity"], float(np.max(self.sink.frames[offset:offset+length, :2])))
            if not math.isfinite(peak):
                raise ValueError("Recorded intensities exceed the float32 display range")
            clip["peak_intensity"] = peak
        self.meta.update(status="ready", bytes=int(self.sink.frames.nbytes+self.near_frames.nbytes+self.sink.phases.nbytes+self.near_phases.nbytes))

    def frame(self, ident, clip, index):
        if ident != self.id or self.meta["status"] != "ready":
            raise ValueError("Recording is unavailable or has been replaced")
        if type(clip) is not int or not 0 <= clip < len(self.meta["clips"]):
            raise ValueError("Invalid animation moment")
        if type(index) is not int or not 0 <= index < self.meta["clips"][clip]["frames"]:
            raise ValueError("Invalid animation frame")
        row = int(self.sink.offsets[clip])+index
        return (self.sink.frames[row].tobytes()+self.near_frames[row].tobytes()
                +self.sink.phases[row].tobytes()+self.near_phases[row].tobytes())

    def close(self):
        if self.near_phases is not None:
            self.near_phases.flush()
            self.near_phases._mmap.close()
            self.near_phases = None
        if self.near_frames is not None:
            self.near_frames.flush()
            self.near_frames._mmap.close()
            self.near_frames = None
        if self.sink:
            self.sink.close()
            self.sink = None
        shutil.rmtree(self.directory)
