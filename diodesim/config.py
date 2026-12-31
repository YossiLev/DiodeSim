"""Serializable, strictly validated inputs. Units are explicit in field names."""
from dataclasses import asdict, dataclass, fields
import math

from .arm_optics import midpoint_mm, validate_geometry

C_MM_PS = 0.299792458
RF_RECORD_WINDOWS = 100
RECOVERY_EPSILON_PS = 1e-9


def rf_sampling(samples, dt_ps):
    """About 1000 inputs/bin, limited to ~50 ps/bin for the 0–1 GHz display."""
    bins = min(samples, max(math.ceil(samples/1000), math.ceil(samples*dt_ps/50)))
    return bins, max(1, samples//bins)


def capture_bins(samples, dt_ps):
    # Half the requested 10 cm temporal separation (~167 ps per candidate bin).
    return min(samples, max(1, math.ceil(samples*dt_ps/(50/C_MM_PS))))


@dataclass(frozen=True)
class Configuration:
    seed: int = 42
    orientation: str = "absorber_right"
    arm_mode: str = "full"
    wavelength_nm: float = 1064.0
    gain_length_mm: float = 4.5
    absorber_length_mm: float = 0.5
    stripe_width_um: float = 300.0
    window_width_um: float = 450.0
    group_index: float = 3.5
    effective_index: float = 3.4
    optics_geometry: dict | None = None
    temporal_filter_enabled: bool = True
    fundamental_mhz: float = 215.0
    collision_mm: float = 4.75
    gain_current_a: float = 5.0
    absorber_bias_v: float = 4.8
    output_fraction: float = 0.9
    power_density_scale: float = 1.0
    nx: int = 32
    nz: int = 40
    temporal_substeps: int = 1
    gain_recovery_ps: float = 2000.0
    absorber_recovery_ps: float = 20.0
    gain_coefficient_mm: float = 1.3
    absorption_coefficient_mm: float = 1.2
    internal_loss_mm: float = 0.02
    gain_saturation_ps: float = 25.0
    absorber_saturation_ps: float = 2.0
    alpha_gain: float = 2.0
    alpha_absorber: float = 1.0
    noise_amplitude: float = 1e-5
    left_b_m: float = 0.002
    right_b_m: float = 0.002
    left_c_inv_m: float = 0.0
    right_c_inv_m: float = 0.0
    grating_gdd_ps2: float = 2.0
    filter_bandwidth_thz: float = 1.0

    @property
    def recovery_times_ps(self):
        """Safe gain and 4.8 V absorber reference times; preserve raw inputs."""
        return (max(self.gain_recovery_ps, RECOVERY_EPSILON_PS),
                max(self.absorber_recovery_ps, RECOVERY_EPSILON_PS))

    @property
    def length_mm(self):
        return self.gain_length_mm + self.absorber_length_mm

    @property
    def dt_ps(self):
        return self.length_mm * self.group_index / C_MM_PS / self.nz / self.temporal_substeps

    @property
    def roundtrip_steps(self):
        if self.optics_geometry is not None:
            return 2*self.nz*self.temporal_substeps+sum(self.delay_steps)
        return round((1e6 / self.fundamental_mhz) / self.dt_ps)

    @property
    def filter_taps(self):
        if self.arm_mode == "delay_only" or not self.temporal_filter_enabled:
            return 1
        # Cover ±6 characteristic impulse widths; a fixed short FFT block would
        # wrap strongly dispersed pulses when the temporal grid is refined.
        sigma_omega = min(2*math.pi*self.filter_bandwidth_thz, math.pi/self.dt_ps)
        sigma_time = math.hypot(1/sigma_omega, self.grating_gdd_ps2*sigma_omega)
        return max(65, 2*math.ceil(6*sigma_time/self.dt_ps)+1)

    @property
    def delay_steps(self):
        if self.optics_geometry is not None:
            return tuple(round(2*self.optics_geometry[side]["mirror_mm"]/C_MM_PS/self.dt_ps) for side in ("left", "right"))
        # Collision at optical midpoint for equally spaced pulses. Outside the chip,
        # the extra geometrical distance is in air. Actual collisions are outcomes.
        z = self.collision_mm
        optical = self.group_index * (min(max(z, 0), self.length_mm) - self.length_mm / 2)
        optical += min(z, 0) + max(z - self.length_mm, 0)
        external = self.roundtrip_steps - 2 * self.nz * self.temporal_substeps
        difference = 4 * optical / C_MM_PS / self.dt_ps
        left = round((external - difference) / 2)
        return left, external - left

    @property
    def core_state_bytes(self):
        bins, group = rf_sampling(self.roundtrip_steps, self.dt_ps)
        return (4*self.nx*8 + self.roundtrip_steps*3*3*4 + 4*self.nx*self.nx*16 + self.roundtrip_steps*self.nx*16*2
                + (capture_bins(self.roundtrip_steps, self.dt_ps)+3)*5*self.nz*self.nx*8
                + 3*2*2*self.near_cells*self.nx*8
                + bins*RF_RECORD_WINDOWS*8 + 3*(group-1)*8
                + self.nz*self.nx*16*(8 + 2*(self.temporal_substeps if self.temporal_substeps > 1 else 0)))

    @property
    def near_cells(self):
        return min(self.nz, 128)

    @property
    def near_sampling(self):
        # Four complex64 facet traces, with enough history to reach behind
        # the earliest capture in a round trip. Bound diagnostic memory.
        travel = min(self.length_mm/(C_MM_PS*self.dt_ps), max(self.delay_steps)/2)
        horizon = math.ceil(travel + max(0, self.temporal_substeps/2-1))
        samples = self.roundtrip_steps + horizon
        maps_bytes = 3*4*self.near_cells*self.nx*8
        budget = min(64_000_000, 600_000_000 - self.core_state_bytes - maps_bytes)
        points = max(1, budget//(32*self.nx) - 2)
        stride = max(1, math.ceil(samples/points))
        return stride, math.ceil(samples/stride) + 2

    def derived(self):
        left, right = self.delay_steps
        if self.optics_geometry is None:
            ideal_period = 1e6/self.fundamental_mhz
        else:
            one_way_optical_mm = sum(self.optics_geometry[s]["mirror_mm"] for s in ("left", "right")) + self.group_index*self.length_mm
            ideal_period = 2*one_way_optical_mm/C_MM_PS
        _, near_slots = self.near_sampling
        return {
            "arm_source": "optics" if self.optics_geometry is not None else "legacy",
            "geometry_fundamental_mhz": 1e6/ideal_period,
            "nominal_collision_mm": midpoint_mm(self.optics_geometry,self.length_mm,self.group_index) if self.optics_geometry is not None else self.collision_mm,
            "dt_ps": self.dt_ps,
            "temporal_substeps": self.temporal_substeps,
            "chip_delay_samples": self.nz*self.temporal_substeps,
            "dz_um": self.length_mm * 1000 / self.nz,
            "roundtrip_steps": self.roundtrip_steps,
            "filter_taps": self.filter_taps,
            "actual_fundamental_mhz": 1e6 / (self.roundtrip_steps * self.dt_ps),
            "left_delay_ps": left * self.dt_ps,
            "right_delay_ps": right * self.dt_ps,
            "ideal_roundtrip_ps": ideal_period,
            "left_delay_rounding_ps": left*self.dt_ps-2*self.optics_geometry["left"]["mirror_mm"]/C_MM_PS if self.optics_geometry else 0,
            "right_delay_rounding_ps": right*self.dt_ps-2*self.optics_geometry["right"]["mirror_mm"]/C_MM_PS if self.optics_geometry else 0,
            "gain_cells": self.nz - round(self.nz * self.absorber_length_mm / self.length_mm),
            "absorber_cells": round(self.nz * self.absorber_length_mm / self.length_mm),
            "estimated_state_mb": (self.core_state_bytes + 32*self.nx*near_slots
                                   + 3*4*self.near_cells*self.nx*8) / 1e6,
        }

    def to_dict(self):
        return asdict(self)

    def changed(self, **updates):
        return Configuration.from_dict({**self.to_dict(), **updates})

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ValueError("Configuration must be an object")
        allowed = {f.name for f in fields(cls)}
        if set(data) - allowed:
            raise ValueError("Unknown settings: " + ", ".join(sorted(set(data) - allowed)))
        data = dict(data)
        if "optics_geometry" in data:
            data["optics_geometry"] = validate_geometry(data["optics_geometry"])
        cfg = cls(**data)
        if (isinstance(cfg.power_density_scale,bool) or not isinstance(cfg.power_density_scale,(int,float))
                or not math.isfinite(cfg.power_density_scale) or not 1e-15 <= cfg.power_density_scale <= 1e15):
            raise ValueError('power_density_scale must be between 1e-15 and 1e15 W/(µm·a.u.)')
        if not isinstance(cfg.temporal_filter_enabled, bool):
            raise ValueError("temporal_filter_enabled must be boolean")
        for name, value in cfg.to_dict().items():
            if name in ("orientation", "arm_mode", "optics_geometry", "temporal_filter_enabled"):
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{name} must be a finite number")
        for name, lo, hi in [("seed", 0, 2**32 - 1), ("nx", 16, 256), ("nz", 20, 1200), ("temporal_substeps", 1, 64)]:
            value = getattr(cfg, name)
            if not isinstance(value, int) or not lo <= value <= hi:
                raise ValueError(f"{name} must be an integer from {lo} to {hi}")
        if cfg.arm_mode not in ("full", "delay_only"):
            raise ValueError("arm_mode must be full or delay_only")
        if cfg.orientation not in ("absorber_left", "absorber_right"):
            raise ValueError("Unknown diode orientation")
        positive = ["wavelength_nm", "gain_length_mm", "absorber_length_mm", "stripe_width_um",
                    "window_width_um", "group_index", "effective_index", "fundamental_mhz",
                    "absorber_bias_v",
                    "gain_saturation_ps", "absorber_saturation_ps", "filter_bandwidth_thz"]
        for name in positive:
            if not 1e-9 <= getattr(cfg, name) <= 1e7:
                raise ValueError(f"{name} must be between 1e-9 and 10,000,000")
        for name in ("gain_recovery_ps", "absorber_recovery_ps"):
            if not 0 <= getattr(cfg, name) <= 1e7:
                raise ValueError(f"{name} must be between 0 and 10,000,000")
        for name in ["gain_current_a", "gain_coefficient_mm", "absorption_coefficient_mm",
                     "internal_loss_mm", "noise_amplitude"]:
            if not 0 <= getattr(cfg, name) <= 100:
                raise ValueError(f"{name} must be between 0 and 100")
        for name in ["alpha_gain", "alpha_absorber", "left_b_m", "right_b_m", "left_c_inv_m",
                     "right_c_inv_m", "grating_gdd_ps2"]:
            if abs(getattr(cfg, name)) > 1e4:
                raise ValueError(f"{name} magnitude is too large")
        if not 0 <= cfg.output_fraction <= 1:
            raise ValueError("output_fraction must be between 0 and 1")
        if cfg.window_width_um < cfg.stripe_width_um:
            raise ValueError("Computational window must cover the electrical stripe")
        sa_cells = round(cfg.nz * cfg.absorber_length_mm / cfg.length_mm)
        if not 1 <= sa_cells < cfg.nz:
            raise ValueError("Grid must contain at least one gain and one absorber cell")
        if cfg.dt_ps > 100 or cfg.roundtrip_steps < 200 or cfg.roundtrip_steps > 200_000:
            raise ValueError("Requested grid/time sampling is outside this backend's limits")
        if min(cfg.delay_steps) < 100 or cfg.delay_steps[0] <= cfg.filter_taps//2:
            raise ValueError("An arm is too short for the temporal filter or minimum delay")
        if cfg.filter_taps > 8193:
            raise ValueError("Dispersion filter needs more than 8,193 taps; reduce GDD or bandwidth")
        if cfg.core_state_bytes > 600_000_000:
            raise ValueError("Estimated state exceeds the 600 MB prototype limit; reduce grid resolution")
        if cfg.gain_coefficient_mm * cfg.length_mm / cfg.nz > 2:
            raise ValueError("Gain per cell too large; refine nz or reduce gain coefficient")
        return cfg
