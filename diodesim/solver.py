"""Provisional bidirectional x-z envelope solver.

No prescribed pulses, measured output curves, or Gaussian transverse constraint.
The normalized material law is deliberately documented as uncalibrated.
"""
import json
import math
import platform
from pathlib import Path
import zipfile

import numpy as np

from .config import Configuration, RF_RECORD_WINDOWS, rf_sampling
from . import native_backend, captures, nearfield, probes, mirror_screen
from .arm_optics import ABCDOperator, matrices, mirror_grid

SOLVER_VERSION = "traveling-wave-normalized-4"
CONTINUABLE_PARAMETERS = frozenset({
    "gain_current_a", "absorber_bias_v", "output_fraction", "grating_gdd_ps2",
    "gain_recovery_ps", "absorber_recovery_ps"})


def temporal_kernel(config, passive_losses=True):
    if config.arm_mode == "delay_only" or not config.temporal_filter_enabled:
        return None
    omega = 2*np.pi*np.fft.fftfreq(config.filter_taps, d=config.dt_ps)
    attenuation = -.5*(omega/(2*np.pi*config.filter_bandwidth_thz))**2 if passive_losses else 0
    response = np.exp(attenuation-.5j*config.grating_gdd_ps2*omega**2)
    return np.fft.fftshift(np.fft.ifft(response))

CHANNELS = ["left_mirror", "right_mirror", "left_in", "left_out", "right_in",
            "right_out", "output_near", "output_far"]


def normalized(values):
    values = np.asarray(values, dtype=float)
    peak = float(np.max(values)) if values.size else 0
    return (values / peak if peak > 0 else values).tolist()


def decimate(x, y, limit=800, peak=False):
    """Keep narrow pulses in a full-cavity view rather than skipping their peaks."""
    x, y = np.asarray(x), np.asarray(y)
    if len(x) <= limit:
        return {"x": x.tolist(), "y": y.tolist()}
    edges = np.linspace(0, len(x), limit + 1, dtype=int)
    inds = [a + np.argmax(y[a:b]) if peak else (a + b - 1) // 2
            for a, b in zip(edges[:-1], edges[1:])]
    return {"x": x[inds].tolist(), "y": y[inds].tolist()}


def m_squared(field, x_m):
    """Second-moment M² of an incoherent temporal mixture of scalar fields.

    kx = -i d/dx; M² = 2 sqrt(var(x)var(kx)-cov(x,kx)^2).
    Finite periodic window must contain the tails; no intensity-only Gaussian fit.
    """
    e = np.atleast_2d(field)
    dx = x_m[1] - x_m[0]
    k = 2 * np.pi * np.fft.fftfreq(len(x_m), d=dx)
    ke = np.fft.ifft(np.fft.fft(e, axis=-1) * k, axis=-1)
    intensity = np.abs(e)**2
    power = float(intensity.sum())
    if power <= 1e-28:
        return None
    ex = float((intensity * x_m).sum() / power)
    ex2 = float((intensity * x_m**2).sum() / power)
    ek = float(np.real((e.conj() * ke).sum()) / power)
    ek2 = float((np.abs(ke)**2).sum() / power)
    exk = float(np.real((e.conj() * ke * x_m).sum()) / power)
    det = (ex2 - ex**2) * (ek2 - ek**2) - (exk - ex * ek)**2
    return float(2 * np.sqrt(max(det, 0)))


def m2_from_moments(moments):
    power, x, x2, k, k2, xk = moments
    if power <= 1e-28:
        return None
    det = (x2/power-(x/power)**2)*(k2/power-(k/power)**2)-(xk/power-x*k/power**2)**2
    return float(2*np.sqrt(max(0, det)))


class DelayArm:
    def __init__(self, delay, nx, transfer, kernel=None, *, delay_only=False, spatial=None):
        self.delay_only = delay_only
        self.kernel = np.array([1.0], dtype=complex) if delay_only or kernel is None else kernel
        self.history = np.zeros((len(self.kernel), nx), dtype=complex)
        # A symmetric FIR adds its center delay; remove it from pure storage delay.
        self.buffer = np.zeros((delay - len(self.kernel)//2, nx), dtype=complex)
        self.index = 0
        self.hindex = 0
        self.transfer = transfer
        self.spatial = spatial
        # Look ahead only into already stored, causally available delayed data.
        # No new input can reach the return plane within this block.
        self.block_size = min(1024, len(self.buffer))
        self.cache = np.zeros((self.block_size, nx), dtype=complex)
        self.cache_index = self.block_size
        self.fft_size = 1 << (len(self.kernel)-1+self.block_size-1).bit_length()
        self.kernel_fft = None if delay_only else np.fft.fft(self.kernel, n=self.fft_size)[:, None]

    def _filtered(self, future, size, kernel_fft):
        """Filter a block of stored inputs with the current overlap history."""
        length = len(self.kernel)
        if length > 1:
            past = self.history[(self.hindex-np.arange(length-1, 0, -1)) % length]
            inputs = np.concatenate((past, future), axis=0)
            spectrum = np.fft.fft(inputs, n=size, axis=0)
            filtered = np.fft.ifft(spectrum*kernel_fft, axis=0)
            valid = filtered[length-1:length-1+len(future)]
        else:
            valid = future*self.kernel[0]
        # The fixed transverse linear transform commutes with temporal filtering.
        if self.spatial is not None:
            return self.spatial.apply(valid)
        return np.fft.ifft(np.fft.fft(valid, axis=1)*self.transfer, axis=1)

    def _refill(self):
        """Overlap-save linear convolution, with no periodic block boundary seam."""
        future = self.buffer[(self.index+np.arange(self.block_size)) % len(self.buffer)]
        self.cache[:] = self._filtered(future, self.fft_size, self.kernel_fft)
        self.cache_index = 0

    def step(self, incoming):
        if self.delay_only:
            result = self.buffer[self.index].copy()
            self.buffer[self.index] = incoming
            self.index = (self.index+1) % len(self.buffer)
            return result
        if self.cache_index == self.block_size:
            self._refill()
        if len(self.kernel) > 1:
            self.history[self.hindex] = self.buffer[self.index]
            self.hindex = (self.hindex+1) % len(self.kernel)
        self.buffer[self.index] = incoming
        self.index = (self.index + 1) % len(self.buffer)
        result = self.cache[self.cache_index].copy()
        self.cache_index += 1
        return result

    def with_kernel(self, kernel):
        """Re-express the retained raw stream for a new delay-compensated FIR.

        A larger impulse window can require older inputs no longer retained.
        Only that missing prefix is zero-filled and explicitly reported.
        """
        delay = len(self.buffer)+len(self.kernel)//2
        result = DelayArm(delay, self.buffer.shape[1], self.transfer, kernel,
                          delay_only=self.delay_only, spatial=self.spatial)
        raw = np.concatenate((self.history[(self.hindex+np.arange(len(self.history))) % len(self.history)],
                              self.buffer[(self.index+np.arange(len(self.buffer))) % len(self.buffer)]))
        needed = len(result.history)+len(result.buffer)
        missing = max(0, needed-len(raw))
        if missing:
            raw = np.pad(raw, ((missing, 0), (0, 0)))
        raw = raw[-needed:]
        result.history[:] = raw[:len(result.history)]
        result.buffer[:] = raw[len(result.history):]
        # Cache is derived from raw fields; invalidate it to apply the new filter.
        return result, missing

    def preview(self, count):
        """Read returns already determined by stored arm data, without advancing."""
        cached = self.cache[self.cache_index:self.cache_index+count]
        if len(cached) == count:
            return cached.copy()
        future = self.buffer[(self.index+np.arange(count)) % len(self.buffer)]
        if self.delay_only:
            return future
        size = 1 << (len(self.kernel)+count-2).bit_length()
        kernel_fft = self.kernel_fft if size == self.fft_size else np.fft.fft(self.kernel, n=size)[:, None]
        fields = self._filtered(future, size, kernel_fft)
        fields[:len(cached)] = cached
        return fields


class TravelingWaveSolver:
    def __init__(self, config, *, _restoring=False, test_options=None):
        options = {"gain_enabled":True,"absorber_enabled":True,"passive_losses_enabled":True}
        if test_options is not None:
            if (not isinstance(test_options, dict) or set(test_options)-set(options)
                    or any(not isinstance(v,bool) for v in test_options.values())):
                raise ValueError("Invalid material test switches")
            options.update(test_options)
        self.test_options = options
        self.config = config
        self._native = native_backend.load_library()
        self.environment = {"numpy": np.__version__, "python": platform.python_version(),
                            "backend": "numpy-cpu", "precision": "complex128/float64"}
        if self._native is not None:
            self.environment["backend"] = "c-fftw-cpu-12"
            self.environment["fftw"] = self._native.diodesim_fftw_version().decode()
        self.replay_warning = None
        self.parameter_changes = []
        c = config
        self.x_um = (np.arange(c.nx) + .5 - c.nx/2) * c.window_width_um / c.nx
        self.z_mm = (np.arange(c.nz) + .5) * c.length_mm / c.nz
        n_abs = round(c.nz * c.absorber_length_mm / c.length_mm)
        self.gain_mask = np.ones(c.nz, dtype=bool)
        self.gain_mask[:n_abs] = c.orientation != "absorber_left"
        self.gain_mask[-n_abs:] = c.orientation == "absorber_left"
        self.stripe = (np.abs(self.x_um) < c.stripe_width_um/2).astype(float)
        # A padded absorbing numerical boundary, not an extra intracavity slit.
        edge = np.maximum(0, (np.abs(self.x_um)-.42*c.window_width_um)/(.08*c.window_width_um))
        self.edge = (np.exp(-.2 * edge**4 * c.temporal_substeps)
                     if self.test_options["passive_losses_enabled"] else np.ones(c.nx))
        seeds = np.random.SeedSequence(c.seed).spawn(3)
        self.rng_initial, self.rng_plus, self.rng_minus = [np.random.default_rng(s) for s in seeds]
        shape = (c.nz, c.nx)
        self.plus = np.empty(shape, dtype=complex) if _restoring else self._noise(self.rng_initial, shape)*c.noise_amplitude
        self.minus = np.empty(shape, dtype=complex) if _restoring else self._noise(self.rng_initial, shape)*c.noise_amplitude
        # Section histories retain fine temporal samples without updating every
        # fine spatial sample. Entry q reads the field from K time steps ago.
        history_shape = (c.temporal_substeps if c.temporal_substeps > 1 else 0, c.nz, c.nx)
        self.plus_history = np.empty(history_shape, dtype=complex)
        self.minus_history = np.empty(history_shape, dtype=complex)
        if not _restoring and c.temporal_substeps > 1:
            self.plus_history[:] = self._noise(self.rng_initial, history_shape)*c.noise_amplitude
            self.minus_history[:] = self._noise(self.rng_initial, history_shape)*c.noise_amplitude
            self.plus_history[-1] = self.plus
            self.minus_history[-1] = self.minus
        self.carriers = np.where(self.gain_mask[:, None], self.pump, 0.0) * np.ones((1, c.nx))
        self.carriers *= self.stripe
        wavelength_m = c.wavelength_nm * 1e-9
        self.kx = 2*np.pi*np.fft.fftfreq(c.nx, d=c.window_width_um/c.nx*1e-6)
        self.kvac = 2*np.pi/wavelength_m
        self.diffract = np.exp(-1j*self.kx**2*(c.length_mm/c.nz*1e-3)
                               / (2*self.kvac*c.effective_index))
        left_steps, right_steps = c.delay_steps
        bypass = c.arm_mode == "delay_only"
        kernel = temporal_kernel(c, self.test_options["passive_losses_enabled"])
        # Material planes lie at section centers. The extra K-1 samples in
        # each arm represent the two half-section transits at that chip facet.
        self.arm_maps = {}
        self.arm_operators = {}
        self.mirror_operators = {}
        self.channel_x = np.tile(self.x_um*1e-6, (8, 1))
        self.spatial_warnings = []
        if c.optics_geometry is not None and not bypass:
            for side in ("left", "right"):
                one, full = matrices(c.optics_geometry, side)
                xm = mirror_grid(one, self.x_um*1e-6, wavelength_m)
                self.arm_maps[side] = {"one_way": one.tolist(), "roundtrip": full.tolist()}
                self.arm_operators[side] = ABCDOperator(full, self.x_um*1e-6, self.x_um*1e-6, wavelength_m)
                self.mirror_operators[side] = ABCDOperator(one, self.x_um*1e-6, xm, wavelength_m)
                self.channel_x[0 if side == "left" else 1] = xm
                if self.arm_operators[side].output_phase_step > np.pi:
                    self.spatial_warnings.append(side+": ABCD wavefront phase is undersampled near the lateral window edge; refine nx and check convergence")
                if self.mirror_operators[side].output_phase_step > np.pi:
                    self.spatial_warnings.append(side+": mirror wavefront phase is undersampled near its lateral window edge; refine nx before interpreting mirror M²")
        self.channel_kx = np.array([2*np.pi*np.fft.fftfreq(c.nx, d=x[1]-x[0]) for x in self.channel_x])
        entry_delay = c.temporal_substeps-1
        self.left = DelayArm(left_steps+entry_delay, c.nx, self.arm_transfer(c.left_b_m), kernel, delay_only=bypass, spatial=self.arm_operators.get("left"))
        self.right = DelayArm(right_steps+entry_delay, c.nx, self.arm_transfer(c.right_b_m), delay_only=bypass, spatial=self.arm_operators.get("right"))
        self.step_number = 0
        self.output = np.zeros((c.roundtrip_steps, c.nx), dtype=complex)
        self.profiles = np.zeros((len(CHANNELS), c.nx))
        self.profile_sums = np.zeros_like(self.profiles)
        # Temporal mixtures require sums of moments, not averages of per-slice M².
        self.moment_sums = np.zeros((7, 6))
        self.moments = np.zeros((7, 6))
        self.last_fields = np.zeros((len(CHANNELS), c.nx), dtype=complex)
        self.history = []
        self.output_power = np.zeros(c.roundtrip_steps)
        self.rf_bins, self.rf_group = rf_sampling(c.roundtrip_steps, c.dt_ps)
        self.rf_history = np.zeros((RF_RECORD_WINDOWS, self.rf_bins))
        self.rf_filter_history = np.zeros((3, self.rf_group-1))
        self.rf_windows = 0
        self._analysis_cache = None
        captures.initialize(self)
        nearfield.initialize(self)
        probes.initialize(self)
        mirror_screen.initialize(self)

    def _reduce_rf_window(self, power):
        """Streaming low-pass then equal-duration intensity averages, O(N).

        Three causal moving averages suppress aliases before decimation. Their
        tails cross RT boundaries and are checkpointed. Fractional boundary bins
        preserve uniform timestamps and include every input (no dropped remainder).
        """
        values = power
        group = self.rf_group
        if group > 1:
            for stage in range(3):
                padded = np.concatenate((self.rf_filter_history[stage], values))
                self.rf_filter_history[stage] = padded[-(group-1):]
                integral = np.concatenate(([0.0], np.cumsum(padded)))
                values = np.maximum((integral[group:]-integral[:-group])/group, 0)
        edges = np.linspace(0, len(values), self.rf_bins+1)
        integral = np.concatenate(([0.0], np.cumsum(values)))
        return np.maximum(np.diff(np.interp(edges, np.arange(len(integral)), integral))
                          / (len(values)/self.rf_bins), 0)

    def _record_rf_window(self):
        """Retain real output intensity, once per completed RT (both engines)."""
        self.rf_history[self.rf_windows % len(self.rf_history)] = self._reduce_rf_window(self.output_power)
        self.rf_windows += 1

    def rf_spectrum(self):
        """Finite-record, mean-removed Hann periodogram, 0–1 GHz.

        Never repeat a single RT or pad missing startup data to claim resolution.
        Only intensity is retained; no extra complex-field history or engine ABI.
        """
        count = min(self.rf_windows, len(self.rf_history))
        if not count:
            return {"x": [], "y": [], "windows": 0, "max_windows": RF_RECORD_WINDOWS, "duration_ns": 0,
                    "resolution_mhz": None, "end_roundtrip": None}
        order = (np.arange(count) + self.rf_windows-count) % len(self.rf_history)
        record = self.rf_history[order].reshape(-1)
        sample_ps = self.config.roundtrip_steps*self.config.dt_ps/self.rf_bins
        duration_ns = len(record)*sample_ps/1000
        signal = (record-record.mean())*np.hanning(len(record))
        frequencies = np.fft.rfftfreq(len(record), d=sample_ps/1000)
        band = frequencies <= 1.0
        power = np.abs(np.fft.rfft(signal)[band])**2
        db = 10*np.log10(np.maximum(power/max(float(power.max()), 1e-300), 1e-12))
        return {"x": frequencies[band].tolist(), "y": db.tolist(),
                "windows": count, "max_windows": RF_RECORD_WINDOWS,
                "duration_ns": duration_ns, "resolution_mhz": 1000/duration_ns,
                "end_roundtrip": self.step_number//self.config.roundtrip_steps,
                "window": "Hann", "sample_interval_ps": sample_ps,
                "samples_per_bin": self.config.roundtrip_steps/self.rf_bins,
                "filter": "three causal moving averages + bin averaging"}

    @property
    def pump(self):
        return self.config.gain_current_a / (self.config.gain_current_a + 1.0)

    @staticmethod
    def _noise(rng, shape):
        return (rng.standard_normal(shape) + 1j*rng.standard_normal(shape)) / np.sqrt(2)

    def arm_transfer(self, b_m):
        if self.config.arm_mode == "delay_only":
            return np.ones(self.config.nx, dtype=complex)
        return np.exp(-1j*self.kx**2*b_m/(2*self.kvac))

    def arm_field(self, e, b_m, c_inv_m):
        """Restricted first-order map: free B followed by a thin phase C.

        This is not a general ABCD map; UI and documentation expose that limit.
        """
        if self.config.arm_mode == "delay_only":
            return e.copy()
        return np.fft.ifft(np.fft.fft(e)*self.arm_transfer(b_m)) * np.exp(
            .5j*self.kvac*c_inv_m*(self.x_um*1e-6)**2)

    def update_parameters(self, updates):
        """Change only approved operating parameters at a paused RT boundary."""
        if not isinstance(updates, dict) or set(updates)-CONTINUABLE_PARAMETERS:
            raise ValueError("Only the six operating parameters may change on Continue")
        candidate = Configuration.from_dict({**self.config.to_dict(), **updates})
        changed = {key: {"old": getattr(self.config, key), "new": getattr(candidate, key)}
                   for key in updates if getattr(self.config, key) != getattr(candidate, key)}
        if not changed:
            return {"updated": {}, "filter_history_padded_samples": 0}
        if self.step_number % self.config.roundtrip_steps:
            raise ValueError("Operating parameters may change only at a round-trip boundary")
        # Validate and allocate everything before touching live state.
        replacement, padded = None, 0
        if ("grating_gdd_ps2" in changed and candidate.arm_mode != "delay_only"
                and candidate.temporal_filter_enabled):
            retained = len(self.left.history)+len(self.left.buffer)
            replacement, padded = self.left.with_kernel(temporal_kernel(candidate, self.test_options["passive_losses_enabled"]))
            # Pre-start inputs are known zeros, not missing measured history.
            padded = min(padded, max(0, self.step_number-retained))
        event = {"step": self.step_number,
                 "time_ns": self.step_number*self.config.dt_ps/1000,
                 "changes": changed, "filter_history_padded_samples": padded,
                 "filter_history_padding_ps": padded*self.config.dt_ps}
        if replacement is not None:
            self.left = replacement
        self.config = candidate
        self.parameter_changes.append(event)
        self._analysis_cache = None
        return {"updated": changed, "filter_history_padded_samples": padded,
                "filter_history_padding_ps": padded*self.config.dt_ps,
                "grating_filter_active": candidate.arm_mode != "delay_only" and candidate.temporal_filter_enabled}

    def advance_roundtrips(self, n_roundtrips=1, *, progress=None):
        """Advance a complete increment in one engine call (default: one RT)."""
        if isinstance(n_roundtrips, bool) or not isinstance(n_roundtrips, int) or not 1 <= n_roundtrips <= 10000:
            raise ValueError("n_roundtrips must be an integer from 1 to 10,000")
        self.advance(n_roundtrips*self.config.roundtrip_steps, progress=progress)

    def advance(self, steps, *, progress=None):
        if isinstance(steps, bool) or not isinstance(steps, int) or steps < 0:
            raise ValueError("steps must be a nonnegative integer")
        if self._native is not None:
            return native_backend.advance(self, steps, progress)
        self._advance_python(steps, progress=progress)

    def _advance_python(self, steps, *, progress=None):
        c = self.config
        dt = c.dt_ps
        dz = c.length_mm/c.nz
        gain = self.gain_mask[:, None]
        # Explicitly provisional bias law, relative to reference bias 4.8 V.
        bias_scale = c.absorber_bias_v/4.8
        gain_tau,absorber_tau = c.recovery_times_ps
        tau = np.where(gain, gain_tau, absorber_tau/bias_scale**2)
        sat = np.where(gain, c.gain_saturation_ps, c.absorber_saturation_ps)
        target = np.where(gain, self.pump, 0.0) * self.stripe
        enabled = np.where(gain, self.test_options["gain_enabled"], self.test_options["absorber_enabled"])
        passive = self.test_options["passive_losses_enabled"]
        alpha = np.where(gain, c.alpha_gain, c.alpha_absorber)*enabled
        for _ in range(steps):
            left_out = self.minus[0].copy()
            right_out = self.plus[-1].copy()
            left_in = self.left.step(left_out)
            right_before_coupler = self.right.step(right_out)
            # C phase is separate from the B transfer inside each delay arm.
            if c.arm_mode == "full" and c.optics_geometry is None:
                left_in *= np.exp(.5j*self.kvac*c.left_c_inv_m*(self.x_um*1e-6)**2)
                right_before_coupler *= np.exp(.5j*self.kvac*c.right_c_inv_m*(self.x_um*1e-6)**2)
            reflectivity = .995 if c.arm_mode == "full" and passive else 1.0
            left_in *= math.sqrt(reflectivity)
            extract = c.output_fraction if passive else 0
            output = math.sqrt(extract) * right_before_coupler
            right_in = math.sqrt((1-extract)*reflectivity) * right_before_coupler
            intensity = np.abs(self.plus)**2 + np.abs(self.minus)**2
            stim = intensity/sat*enabled
            # Exact frozen-field solution of local population equation.
            rate = 1/tau + stim
            drive = target/tau + np.where(gain, 0, stim)
            equilibrium = drive/rate
            old_carriers = self.carriers
            self.carriers = equilibrium + (old_carriers-equilibrium)*np.exp(-rate*dt)
            mid = .5*(old_carriers+self.carriers)
            local_gain = np.where(gain, c.gain_coefficient_mm*(mid-.3),
                                  -c.absorption_coefficient_mm*bias_scale*(1-mid))
            local_gain = local_gain*self.stripe*enabled
            if passive:
                local_gain -= c.internal_loss_mm+(1-self.stripe)*3.0
            factor = np.exp(.5*dz*(local_gain - 1j*alpha*local_gain))
            head = self.step_number % c.temporal_substeps
            source_plus = self.plus_history[head] if c.temporal_substeps > 1 else self.plus
            source_minus = self.minus_history[head] if c.temporal_substeps > 1 else self.minus
            self.plus[1:] = source_plus[:-1]
            self.plus[0] = left_in
            self.minus[:-1] = source_minus[1:]
            self.minus[-1] = right_in
            self.plus *= factor
            self.minus *= factor
            self.plus = np.fft.ifft(np.fft.fft(self.plus, axis=1)*self.diffract, axis=1)
            self.minus = np.fft.ifft(np.fft.fft(self.minus, axis=1)*self.diffract, axis=1)
            noise_scale = c.noise_amplitude*np.sqrt(dt*c.temporal_substeps)*np.sqrt(self.carriers)*self.stripe
            self.plus += noise_scale*self._noise(self.rng_plus, self.plus.shape)
            self.minus += noise_scale*self._noise(self.rng_minus, self.minus.shape)
            self.plus *= self.edge
            self.minus *= self.edge
            if c.temporal_substeps > 1:
                self.plus_history[head] = self.plus
                self.minus_history[head] = self.minus
            captures.sample(self)
            probes.sample(self)
            self.output[self.step_number % len(self.output)] = output
            self.output_power[self.step_number % len(self.output)] = np.sum(np.abs(output)**2)
            # Geometry-linked runs use full one-way maps; legacy runs use midpoint proxies.
            lm = self.mirror_operators["left"].apply(left_out) if self.mirror_operators else self.arm_field(left_out, c.left_b_m/2, c.left_c_inv_m/2)
            rm = self.mirror_operators["right"].apply(right_out) if self.mirror_operators else self.arm_field(right_out, c.right_b_m/2, c.right_c_inv_m/2)
            far = np.fft.fftshift(np.fft.fft(output, norm="ortho"))
            self.last_fields[:] = [lm, rm, left_in, left_out, right_in, right_out, output, far]
            nearfield.record(self)
            self.profile_sums += np.abs(self.last_fields)**2
            ef = self.last_fields[:7]
            ef_spectrum = np.fft.fft(ef, axis=1)
            mirror_screen.sample(self, ef_spectrum[:2])
            k_ef = np.fft.ifft(ef_spectrum*self.channel_kx[:7], axis=1)
            ii = np.abs(ef)**2
            xx = self.channel_x[:7]
            ek = np.real(ef.conj()*k_ef)
            self.moment_sums += np.column_stack((ii.sum(axis=1), (ii*xx).sum(axis=1),
                (ii*xx**2).sum(axis=1), ek.sum(axis=1), (np.abs(k_ef)**2).sum(axis=1),
                (ek*xx).sum(axis=1)))
            self.step_number += 1
            sink = getattr(self, "_animation_sink", None)
            if sink is not None:
                sink.sample(self)
            if self.step_number % len(self.output) == 0:
                captures.finish(self)
                self._record_rf_window()
                mirror_screen.finish(self)
                self.profiles[:] = self.profile_sums / len(self.output)
                self.profile_sums.fill(0)
                self.moments[:] = self.moment_sums
                self.moment_sums.fill(0)
                power = self.output_power*c.window_width_um/c.nx
                self.history.append([self.step_number//len(self.output), float(power.sum()*dt)])
                if len(self.history) > 10_000:
                    self.history = self.history[-10_000:]
            if progress is not None and self.step_number % 64 == 0:
                progress()
            if not np.isfinite(self.plus).all() or not np.isfinite(self.minus).all():
                raise FloatingPointError("Field overflow: reduce coefficients or refine the grid")

    def snapshot(self, include_m2=False, compression_gdd=0.0, *, diagnostics=True):
        """Live previews omit temporal FFTs; full analysis runs on pause/request.

        Diagnostic arrays are cached with their own step/GDD provenance. Live
        previews explicitly mark them as deferred instead of relabeling old data.
        """
        c = self.config
        order = (np.arange(len(self.output)) + self.step_number) % len(self.output)
        power = self.output_power[order]
        power_factor = c.power_density_scale*c.window_width_um/c.nx
        maxp = float(power.max())
        center = int(np.argmax(power))
        radius = max(5, min(len(power)//2-1, round(80/c.dt_ps)))
        local_indices = (center + np.arange(-radius, radius+1)) % len(power)
        local_time = np.arange(-radius, radius+1)*c.dt_ps
        key = self.step_number, compression_gdd
        if diagnostics and (self._analysis_cache is None or self._analysis_cache[0] != key):
            e = self.output[order]
            spectrum = np.fft.fft(e, axis=0)
            omega = 2*np.pi*np.fft.fftfreq(len(e), d=c.dt_ps)
            spec = np.fft.fftshift(np.sum(np.abs(spectrum)**2, axis=1))
            frequencies = np.fft.fftshift(omega/(2*np.pi))
            autocorrelation = np.fft.ifft(np.abs(np.fft.fft(power))**2).real
            compressed = np.fft.ifft(spectrum*np.exp(-.5j*compression_gdd*omega[:, None]**2), axis=0)
            cp = np.sum(np.abs(compressed)**2, axis=1)
            cc = int(cp.argmax())
            ci = (cc + np.arange(-radius, radius+1)) % len(cp)
            self._analysis_cache = key, {
                "compressed": {"x": local_time.tolist(), "y": normalized(cp[ci])},
                "compressed_power": {"x": local_time.tolist(), "y": (cp[ci]*power_factor).tolist()},
                "autocorrelation": {"x": local_time.tolist(), "y": normalized(autocorrelation[(np.arange(-radius, radius+1))%len(e)])},
                "spectrum": decimate(frequencies, 10*np.log10(np.maximum(spec/max(float(spec.max()), 1e-300), 1e-12))),
                "rf": self.rf_spectrum(),
            }
        empty = {name: {"x": [], "y": []} for name in ("compressed", "autocorrelation", "spectrum", "rf")}
        analysis_key, analysis_data = self._analysis_cache or ((None, None), empty)
        width = None
        if maxp > 1e-24:
            count = 1
            for direction in [-1, 1]:
                k = 1
                while k < len(power)//2 and power[(center+direction*k)%len(power)] >= .5*maxp:
                    k += 1
                count += k-1
            width = count*c.dt_ps
        peaks = np.where((power > np.roll(power, 1)) & (power >= np.roll(power, -1))
                         & (power > .3*maxp))[0] if maxp > 1e-24 else []
        channels = {}
        for i, name in enumerate(CHANNELS):
            spatial = self.profiles[i] if self.step_number >= len(power) else self.profile_sums[i]/max(1, self.step_number)
            axis = self.channel_x[i]*1e6
            unit = "μm"
            if name == "output_far":
                axis = np.fft.fftshift(self.kx)/self.kvac*1000
                unit = "mrad"
            moments = self.moments if self.step_number >= len(power) else self.moment_sums
            channels[name] = {"x": axis.tolist(), "y": normalized(spatial), "unit": unit,
                              "m2": m2_from_moments(moments[min(i, 6)]) if include_m2 else None}
        for i, name in enumerate(CHANNELS[:2]):
            channels[name]["fourier_screen"] = mirror_screen.payload(self, i)
        m2 = channels["output_near"]["m2"]
        energy_au = float(power.sum()*c.dt_ps*c.window_width_um/c.nx)
        # Preview downsampling affects transport/display only; solver arrays and
        # paused/exported snapshots always retain the full numerical resolution.
        iz = np.arange(c.nz) if diagnostics else np.unique(np.linspace(0, c.nz-1, min(c.nz, 160), dtype=int))
        ix = np.arange(c.nx) if diagnostics else np.unique(np.linspace(0, c.nx-1, min(c.nx, 128), dtype=int))
        selection = np.ix_(iz, ix)
        exterior = nearfield.reconstruct(self, self.step_number, complex_fields=True)
        return {
            "config": c.to_dict(), "derived": c.derived(), "solver": SOLVER_VERSION,
            "environment": self.environment, "replay_warning": self.replay_warning,
            "test_options": self.test_options,
            "parameter_changes": list(self.parameter_changes),
            "optical_arm_maps_si": self.arm_maps, "spatial_warnings": self.spatial_warnings,
            "mirror_profile_reference": "outgoing facet samples transformed to mirror; time window referenced to facet, no half-arm temporal filter assumption" if self.mirror_operators else "legacy midpoint proxy",
            "step": self.step_number, "roundtrip": self.step_number//len(power),
            "fractional_roundtrip": self.step_number/len(power),
            "time_ns": self.step_number*c.dt_ps/1000,
            "metrics": {"peak_power_au": maxp, "fwhm_ps": width,
                        "peaks_above_30_percent": len(peaks), "m2_output": m2,
                        "output_energy_au": energy_au,
                        "peak_power_w": maxp*power_factor,
                        "output_energy_pj": energy_au*c.power_density_scale,
                        "average_output_power_w": energy_au*c.power_density_scale/(len(power)*c.dt_ps)},
            "units": {"power":"W","energy":"pJ","power_density":"W/µm",
                      "power_density_scale":c.power_density_scale,
                      "energy_reference":"Extracted output over the latest cavity window; all pulses combined"},
            "power": {
                "train": decimate(np.arange(len(power))*c.dt_ps/1000,power*power_factor,peak=True),
                "pulse": {"x":local_time.tolist(),"y":(power[local_indices]*power_factor).tolist()},
                "compressed": analysis_data.get('compressed_power',{'x':[],'y':[]}),
                "history": {"x":[p[0] for p in self.history],
                            "y":[p[1]*c.power_density_scale for p in self.history]}},
            "train": decimate(np.arange(len(power))*c.dt_ps/1000, power, peak=True),
            "pulse": {"x": local_time.tolist(), "y": normalized(power[local_indices])},
            **analysis_data,
            "compression_gdd_ps2": analysis_key[1],
            "analysis": {"step": analysis_key[0],
                         "roundtrip": analysis_key[0]/len(power) if analysis_key[0] is not None else None,
                         "deferred": not diagnostics,
                         "current": analysis_key == key,
                         "requested_compression_gdd_ps2": compression_gdd},
            "preview": not diagnostics,
            "history": {"x": [p[0] for p in self.history], "y": [p[1] for p in self.history]},
            "diode_probes": probes.snapshot(self),
            "diode_captures": captures.snapshot(self, selection, diagnostics),
            "near_field": nearfield.payload(self, np.abs(exterior)**2, ix, diagnostics, fields=exterior),
            "phases": {"plus": np.mod(np.angle(self.plus[selection]),2*np.pi).tolist(),
                       "minus": np.mod(np.angle(self.minus[selection]),2*np.pi).tolist()},
            "maps": {"plus": (np.abs(self.plus[selection])**2).tolist(),
                     "minus": (np.abs(self.minus[selection])**2).tolist(), "carriers": self.carriers[selection].tolist()},
            "axes": {"x_um": self.x_um[ix].tolist(), "z_mm": self.z_mm[iz].tolist()},
            "channels": channels,
        }

    def save(self, path, *, compressed=True):
        arrays = {name: getattr(self, name) for name in
                  ["plus", "minus", "carriers", "output", "output_power", "profiles", "profile_sums", "last_fields", "moment_sums", "moments", "plus_history", "minus_history", "rf_history", "rf_filter_history", *captures.ARRAYS, *nearfield.ARRAYS, "probe_traces", *mirror_screen.ARRAYS]}
        metadata = {"solver": SOLVER_VERSION, "schema": 3, "config": self.config.to_dict(),
                    "environment": self.environment, "parameter_changes": self.parameter_changes,
                    "test_options": self.test_options,
                    "step_number": self.step_number, "history": self.history, "rng": {}, "arms": {},
                    "rf_windows": self.rf_windows, "capture_events": self.capture_events,
                    "capture_roundtrip": self.capture_roundtrip, "capture_start_step": self.capture_start_step,
                    "capture_phase_roundtrip": self.capture_phase_roundtrip, "capture_phase_start_step": self.capture_phase_start_step,
                    "near_start_step": self.near_start_step,
                    "mirror_screen_start_step": self.mirror_screen_start_step,
                    "probes": {"x_um": self.probe_x_um, "start_step": self.probe_start_step}}
        for name in ["initial", "plus", "minus"]:
            metadata["rng"][name] = getattr(self, "rng_"+name).bit_generator.state
        for name in ["left", "right"]:
            arm = getattr(self, name)
            arrays[name+"_buffer"] = arm.buffer
            arrays[name+"_history"] = arm.history
            arrays[name+"_cache"] = arm.cache
            metadata["arms"][name] = {"index": arm.index, "hindex": arm.hindex,
                                      "cache_index": arm.cache_index}
        arrays["metadata"] = np.array(json.dumps(metadata))
        path = Path(path)
        temp = path.with_suffix(".tmp")
        with temp.open("wb") as stream:
            (np.savez_compressed if compressed else np.savez)(stream, **arrays)
        temp.replace(path)

    @classmethod
    def load(cls, path):
        # Bound expanded archive sizes, never deserialize Python objects/pickle.
        with zipfile.ZipFile(path) as archive:
            if sum(i.file_size for i in archive.infolist()) > 900_000_000:
                raise ValueError("Checkpoint is too large")
            # Probe records are optional across all supported historical layouts.
            optional = ("probe_traces", *mirror_screen.ARRAYS)
            base_count = len(archive.infolist()) - sum(name+".npy" in archive.namelist() for name in optional)
            if base_count not in (14, 17, 19, 20, 21, 25, 27, 28, 29, 30):
                raise ValueError("Unexpected checkpoint structure")
        with np.load(path, allow_pickle=False) as data:
            meta = json.loads(str(data["metadata"]))
            legacy = meta.get("schema") == 1 and meta.get("solver") == "traveling-wave-normalized-2"
            previous = meta.get("schema") == 2 and meta.get("solver") == "traveling-wave-normalized-3"
            if not legacy and not previous and (meta.get("schema") != 3 or meta.get("solver") != SOLVER_VERSION):
                raise ValueError("Checkpoint solver version is incompatible")
            config = Configuration.from_dict(meta["config"])
            if (legacy or previous) and config.temporal_substeps != 1:
                raise ValueError("Old checkpoint cannot contain section-delay histories")
            solver = cls(config, _restoring=True, test_options=meta.get("test_options"))
            if meta.get("environment") != solver.environment:
                solver.replay_warning = "Checkpoint environment differs; bitwise replay is not guaranteed. Saved: " + json.dumps(meta.get("environment"))
            if legacy:
                solver.replay_warning = (solver.replay_warning or "") + " Imported version-2 checkpoint. FFT filtering changes floating-point evaluation order; continuation is not bitwise-identical to the old solver."
            names = ["plus", "minus", "carriers", "output", "profiles", "profile_sums", "last_fields", "moment_sums", "moments"]
            if not legacy and not previous:
                names += ["plus_history", "minus_history"]
            for name in names + ([] if legacy else ["output_power"]):
                value = data[name]
                expected = getattr(solver, name)
                if value.shape != expected.shape or value.dtype != expected.dtype or not np.isfinite(value).all():
                    raise ValueError(f"Invalid checkpoint array: {name}")
                setattr(solver, name, np.ascontiguousarray(value))
            if legacy:
                solver.output_power[:] = np.sum(np.abs(solver.output)**2, axis=1)
            if not isinstance(meta["step_number"], int) or meta["step_number"] < 0:
                raise ValueError("Invalid checkpoint time")
            solver.step_number = meta["step_number"]
            if "rf_history" in data:
                record = data["rf_history"]
                count = meta.get("rf_windows")
                if (record.shape not in ((10, config.roundtrip_steps),
                                             (RF_RECORD_WINDOWS, config.roundtrip_steps), solver.rf_history.shape)
                        or record.dtype != solver.rf_history.dtype
                        or not np.isfinite(record).all() or np.any(record < 0)
                        or type(count) is not int or not 0 <= count <= solver.step_number//config.roundtrip_steps):
                    raise ValueError("Invalid checkpoint RF history")
                if "rf_filter_history" in data:
                    tail = data["rf_filter_history"]
                    if (record.shape != solver.rf_history.shape or tail.shape != solver.rf_filter_history.shape
                            or tail.dtype != solver.rf_filter_history.dtype or not np.isfinite(tail).all()):
                        raise ValueError("Invalid checkpoint RF filter history")
                    solver.rf_history[:] = record
                    solver.rf_filter_history[:] = tail
                    solver.rf_windows = count
                else:
                    # Import old full-rate 10/100-RT rings chronologically.
                    # Missing older RTs never become fictitious zero-filled data.
                    valid = min(count, len(record))
                    order = (np.arange(valid) + count-valid) % len(record)
                    for i, row in enumerate(record[order]):
                        solver.rf_history[i] = solver._reduce_rf_window(row)
                    solver.rf_windows = valid
            # Older checkpoints have no multi-RT history; collect fresh complete RTs.
            captures.restore(solver, data, meta)
            nearfield.restore(solver, data, meta)
            history = np.asarray(meta["history"], dtype=float)
            if history.size and (history.ndim != 2 or history.shape[1] != 2 or not np.isfinite(history).all()):
                raise ValueError("Invalid checkpoint history")
            solver.history = history.tolist()
            for name in ["initial", "plus", "minus"]:
                getattr(solver, "rng_"+name).bit_generator.state = meta["rng"][name]
            for name in ["left", "right"]:
                arm = getattr(solver, name)
                for suffix in ["buffer", "history"]:
                    value = data[name+"_"+suffix]
                    if value.shape != getattr(arm, suffix).shape or value.dtype != complex or not np.isfinite(value).all():
                        raise ValueError("Invalid arm buffer")
                    setattr(arm, suffix, np.ascontiguousarray(value))
                for key, bound in [("index", len(arm.buffer)), ("hindex", len(arm.history))]:
                    index = meta["arms"][name][key]
                    if not isinstance(index, int) or not 0 <= index < bound:
                        raise ValueError("Invalid arm index")
                    setattr(arm, key, index)
                if not legacy:
                    cache = data[name+"_cache"]
                    if cache.shape != arm.cache.shape or cache.dtype != complex or not np.isfinite(cache).all():
                        raise ValueError("Invalid arm filter cache")
                    index = meta["arms"][name]["cache_index"]
                    if not isinstance(index, int) or not 0 <= index <= arm.block_size:
                        raise ValueError("Invalid arm cache index")
                    arm.cache[:] = cache
                    arm.cache_index = index
            changes = meta.get("parameter_changes", [])
            if not isinstance(changes, list) or any(
                not isinstance(event, dict) or type(event.get("step")) is not int
                or not 0 <= event["step"] <= solver.step_number
                or not isinstance(event.get("changes"), dict)
                or set(event["changes"])-CONTINUABLE_PARAMETERS for event in changes):
                raise ValueError("Invalid checkpoint operating-parameter history")
            for event in changes:
                for pair in event["changes"].values():
                    if (not isinstance(pair, dict) or set(pair) != {"old", "new"}
                            or any(isinstance(v, bool) or not isinstance(v, (int, float))
                                   or not math.isfinite(v) for v in pair.values())):
                        raise ValueError("Invalid checkpoint operating-parameter values")
            solver.parameter_changes = changes
            probes.restore(solver, data, meta)
            mirror_screen.restore(solver, data, meta)
            return solver
