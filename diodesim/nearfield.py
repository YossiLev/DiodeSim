"""Diagnostic reconstruction in free space from the chip's facet fields."""
import numpy as np

from .config import C_MM_PS

CORE_ARRAYS = ("near_trace", "near_completed_maps")
ARRAYS = (*CORE_ARRAYS, "near_completed_fields")


def initialize(solver):
    c = solver.config
    solver.near_stride, slots = c.near_sampling
    solver.near_trace = np.zeros((slots, 4, c.nx), dtype=np.complex64)
    solver.near_completed_maps = np.full((3, 2, 2*c.near_cells, c.nx), np.nan)
    solver.near_completed_fields = np.full((3, 2, 2*c.near_cells, c.nx), np.nan, dtype=np.complex64)
    solver.near_start_step = 0


def record(solver):
    step, stride = solver.step_number, solver.near_stride
    if step % stride == 0:
        solver.near_trace[step//stride % len(solver.near_trace)] = solver.last_fields[2:6]


def _distances(config):
    return (np.arange(config.near_cells)+.5) * config.length_mm/config.near_cells


def _facet_samples(solver, arm, channel, indices, returning):
    """Read past facet records and already determined arm returns."""
    stride, trace = solver.near_stride, solver.near_trace
    now = solver.step_number-1
    fields = np.full((len(indices), solver.config.nx), np.nan, dtype=complex)
    if solver.near_start_step == 0:
        fields[indices < 0] = 0  # External fields start dark.
    oldest = max(solver.near_start_step, (now//stride-len(trace)+1)*stride)
    stored = (indices >= oldest) & (indices < now)
    fields[stored] = trace[indices[stored]//stride % len(trace), channel]
    fields[indices == now] = solver.last_fields[channel+2]
    future = (indices > now) & (indices <= now+len(arm.buffer))
    if returning and future.any():
        c = solver.config
        left = channel == 0
        curvature = 0.0 if c.optics_geometry is not None else (c.left_c_inv_m if left else c.right_c_inv_m)
        scale = 1.0 if left else 1-c.output_fraction
        phase = 1.0
        if not arm.delay_only:
            scale *= .995
            phase = np.exp(.5j*solver.kvac*curvature*(solver.x_um*1e-6)**2)
        returns = arm.preview(int(indices[future].max()-now))
        fields[future] = returns[indices[future]-now-1]*np.sqrt(scale)*phase
    if not returning:
        # The next outgoing sample is already at the outermost section plane.
        fields[indices == now+1] = solver.minus[0] if channel == 1 else solver.plus[-1]
    return fields


def reconstruct(solver, step, *, complex_fields=False):
    """Rows are left air, then right air; channels are forward and backward."""
    c = solver.config
    distances = _distances(c)
    result = np.full((2, 2*c.near_cells, c.nx), np.nan, dtype=complex if complex_fields else float)
    if not step:
        return result
    travel = distances/(C_MM_PS*c.dt_ps)
    now, stride = solver.step_number-1, solver.near_stride
    half_section = c.temporal_substeps/2
    for side, arm in enumerate((solver.left, solver.right)):
        # A short arm can end within the requested display extent.
        in_arm = travel <= c.delay_steps[side]/2
        if c.optics_geometry is not None:
            lenses = [l["position_mm"] for l in c.optics_geometry[("left", "right")[side]]["lenses"] if l["type"] != "none"]
            if lenses:
                in_arm &= distances < min(lenses)
        for returning in (False, True):
            sign = -1 if returning else 1
            # Sample j sends the old section field (at j*dt) toward the
            # facet and receives the field reaching the new state at (j+1)*dt.
            offset = half_section if returning else 1-half_section
            target = step-1 - sign*travel[in_arm] + offset
            lo = (np.floor(target/stride)*stride).astype(np.int64)
            hi = lo+stride
            # Insert the latest exact facet sample in the coarse recording grid.
            lo = np.where((lo < now) & (now <= target), now, lo)
            hi = np.where((target <= now) & (now < hi), now, hi)
            if not returning:
                hi = np.minimum(hi, now+1)
            weight = np.divide(target-lo, hi-lo, out=np.zeros_like(target), where=hi != lo)
            hi = np.where(weight == 0, lo, hi)
            channel = 2*side + int(not returning)
            indices, inverse = np.unique(np.concatenate((lo, hi)), return_inverse=True)
            a, b = _facet_samples(solver, arm, channel, indices, returning)[inverse].reshape(2, len(lo), c.nx)
            field = a*(1-weight[:, None]) + b*weight[:, None]
            # Incoming fields are back-propagated from their later facet sample.
            diffraction = np.exp(-1j*sign*distances[in_arm, None]*1e-3*solver.kx**2/(2*solver.kvac))
            propagated = np.fft.ifft(np.fft.fft(field, axis=-1)*diffraction, axis=-1)
            intensity = np.full((c.near_cells, c.nx), np.nan, dtype=complex if complex_fields else float)
            intensity[in_arm] = propagated if complex_fields else np.abs(propagated)**2
            if side == 0:
                result[int(not returning), :c.near_cells] = intensity[::-1]
            else:
                result[int(returning), c.near_cells:] = intensity
    return result


def payload(solver, maps, ix, diagnostics, *, fields=None):
    c = solver.config
    d = _distances(c)
    rows = np.arange(len(d)) if diagnostics else np.linspace(0, len(d)-1, min(len(d), 64), dtype=int)
    selected = np.r_[rows, len(d)+rows]
    z = np.r_[-d[::-1], c.length_mm+d][selected]
    result = {"z_mm": z.tolist(), "samples_per_side": len(rows),
              "trace_dt_ps": solver.near_stride*c.dt_ps}
    for name, values in zip(("plus", "minus"), maps):
        values = values[np.ix_(selected, ix)]
        result[name] = [row.tolist() if np.isfinite(row).all() else None for row in values]
    if fields is not None:
        result["phases"] = {}
        for name, values in zip(("plus", "minus"), fields):
            selected_fields = values[np.ix_(selected, ix)]
            angles = np.mod(np.angle(selected_fields.astype(complex)), 2*np.pi)
            result["phases"][name] = [angle.tolist() if np.isfinite(row).all() else None
                                      for angle, row in zip(angles, selected_fields)]
    return result


def restore(solver, data, metadata):
    if not any(name in data for name in CORE_ARRAYS):
        solver.near_start_step = solver.step_number
        return
    if not all(name in data for name in CORE_ARRAYS):
        raise ValueError("Incomplete near-facet field arrays")
    for name in CORE_ARRAYS:
        value, expected = data[name], getattr(solver, name)
        if value.shape != expected.shape or value.dtype != expected.dtype:
            raise ValueError("Invalid near-facet field array: " + name)
        if name == "near_trace" and not np.isfinite(value).all():
            raise ValueError("Invalid near-facet trace")
        if name == "near_completed_maps" and (np.isinf(value).any() or np.any(value < 0)):
            raise ValueError("Invalid near-facet intensity")
        setattr(solver, name, np.ascontiguousarray(value))
    if "near_completed_fields" in data:
        value = data["near_completed_fields"]
        if value.shape != solver.near_completed_fields.shape or value.dtype != np.complex64 or np.isinf(value).any():
            raise ValueError("Invalid near-facet complex fields")
        solver.near_completed_fields = np.ascontiguousarray(value)
    start = metadata.get("near_start_step")
    if type(start) is not int or not 0 <= start <= solver.step_number:
        raise ValueError("Invalid near-facet recording start")
    solver.near_start_step = start
