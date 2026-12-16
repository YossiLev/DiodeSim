"""Passive 10 cm / f=10 cm / 10 cm Fourier diagnostics at the end mirrors."""
import numpy as np

ARRAYS = ('mirror_screen_profiles', 'mirror_screen_sums')
FOCAL_M = .1


def initialize(solver):
    for name in ARRAYS:
        setattr(solver, name, np.zeros((2, solver.config.nx)))
    solver.mirror_screen_start_step = solver.step_number


def sample(solver, mirror_spectra):
    # Reuse the spectra already computed for transverse moments.
    solver.mirror_screen_sums += abs(mirror_spectra)**2 / solver.config.nx


def finish(solver):
    solver.mirror_screen_profiles[:] = solver.mirror_screen_sums / solver.config.roundtrip_steps
    solver.mirror_screen_sums.fill(0)


def payload(solver, side):
    n, step = solver.config.roundtrip_steps, solver.step_number
    complete = step >= n and (step//n-1)*n >= solver.mirror_screen_start_step
    partial = 0 < step < n and solver.mirror_screen_start_step == 0
    available = complete or partial
    values = (solver.mirror_screen_profiles[side] if complete else
              solver.mirror_screen_sums[side]/max(step, 1))
    values = np.fft.fftshift(values)
    peak = float(values.max())
    dx = solver.channel_x[side, 1]-solver.channel_x[side, 0]
    screen_x = FOCAL_M*solver.config.wavelength_nm*1e-9*np.fft.fftshift(
        np.fft.fftfreq(solver.config.nx, d=dx))
    return {'x': (screen_x*1e6).tolist() if available else [],
            'y': (values/max(peak, 1e-300)).tolist() if available else [],
            'unit': 'μm', 'available': available, 'complete': complete,
            'focal_length_mm': 100, 'mirror_to_lens_mm': 100, 'lens_to_screen_mm': 100}


def restore(solver, data, metadata):
    present = [name in data for name in ARRAYS]
    if not any(present):
        if 'mirror_screen_start_step' in metadata:
            raise ValueError('Missing checkpoint mirror screen arrays')
        initialize(solver)
        return
    start = metadata.get('mirror_screen_start_step')
    if not all(present) or type(start) is not int or not 0 <= start <= solver.step_number:
        raise ValueError('Invalid checkpoint mirror screen record')
    for name in ARRAYS:
        value = data[name]
        if (value.shape != (2, solver.config.nx) or value.dtype != np.float64
                or not np.isfinite(value).all() or np.any(value < 0)):
            raise ValueError('Invalid checkpoint mirror screen array')
        setattr(solver, name, np.ascontiguousarray(value))
    solver.mirror_screen_start_step = start
