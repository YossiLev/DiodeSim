"""Small full-time-resolution rings for three lateral point diagnostics."""
import numpy as np


def initialize(solver, positions=None, start=None):
    if positions is None:
        extent = min(80, solver.config.window_width_um/2)
        positions = (0, extent, -extent)
    values = np.asarray(positions)
    if (values.shape != (3,) or values.dtype.kind not in 'fiu'
            or not np.isfinite(values).all()
            or np.any(np.abs(values) > solver.config.window_width_um/2)):
        raise ValueError('Choose three finite x positions inside the computational window (µm)')
    solver.probe_x_um = values.astype(float).tolist()
    x = [int(np.argmin(abs(solver.x_um-v))) for v in values]
    gain = np.flatnonzero(solver.gain_mask)
    absorber = np.flatnonzero(~solver.gain_mask)
    # Select the central represented material plane in each section.
    z = [int(np.argmin(abs(solver.z_mm-solver.config.length_mm/2))),
         int(gain[(len(gain)-1)//2]), int(absorber[(len(absorber)-1)//2])]
    solver.probe_indices = np.array(x+z, dtype=np.int64)
    solver.probe_start_step = solver.step_number if start is None else start
    solver.probe_traces = np.zeros((solver.config.roundtrip_steps, 3, 3), dtype=np.float32)


def sample(solver):
    x, z = solver.probe_indices[:3], solver.probe_indices[3:]
    row = solver.probe_traces[solver.step_number % len(solver.probe_traces)]
    row[:, 0] = abs(solver.plus[z[0], x])**2 + abs(solver.minus[z[0], x])**2
    row[:, 1] = solver.carriers[z[1], x]
    row[:, 2] = solver.carriers[z[2], x]


def snapshot(solver):
    n, step = len(solver.probe_traces), solver.step_number
    start = max(solver.probe_start_step, step-n)
    steps = np.arange(start, step)
    data = solver.probe_traces[steps % n]
    # Common envelope-preserving time indices for all three curves in each plot.
    # Collection always retains every dt; only chart transport is reduced.
    plots = []
    for i, requested in enumerate(solver.probe_x_um):
        values = data[:, i]
        if len(steps) > 1800:
            chosen = {0, len(steps)-1}
            for block in np.array_split(np.arange(len(steps)), 200):
                for ch in range(3):
                    chosen.add(int(block[np.argmin(values[block, ch])]))
                    chosen.add(int(block[np.argmax(values[block, ch])]))
            selected = np.array(sorted(chosen))
        else:
            selected = np.arange(len(steps))
        plots.append({'requested_x_um': requested,
                      'actual_x_um': float(solver.x_um[solver.probe_indices[i]]),
                      'x': ((steps[selected]-start+1)*solver.config.dt_ps/1000).tolist(),
                      **{name: values[selected, ch].tolist() for ch, name in enumerate(
                          ('beam', 'gain', 'absorber'))}})
    return {'plots': plots, 'roundtrip_ns': n*solver.config.dt_ps/1000,
            'start_time_ns': start*solver.config.dt_ps/1000,
            'end_time_ns': step*solver.config.dt_ps/1000,
            'complete': step-start == n, 'samples': len(steps),
            'dt_ps': solver.config.dt_ps,
            'z_mm': solver.z_mm[solver.probe_indices[3:]].tolist()}


def restore(solver, data, metadata):
    if 'probe_traces' not in data:
        if 'probes' in metadata:
            raise ValueError('Missing checkpoint probe traces')
        initialize(solver)  # Legacy files cannot reconstruct time traces.
        return
    info = metadata.get('probes', {})
    start = info.get('start_step')
    if type(start) is not int or not 0 <= start <= solver.step_number:
        raise ValueError('Invalid checkpoint probe start time')
    initialize(solver, info.get('x_um'), start)
    values = data['probe_traces']
    if (values.shape != solver.probe_traces.shape or values.dtype != np.float32
            or not np.isfinite(values).all() or np.any(values < 0)
            or np.any(values[:, :, 1:] > 1)):
        raise ValueError('Invalid checkpoint probe traces')
    solver.probe_traces[:] = values
