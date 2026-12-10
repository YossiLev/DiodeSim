"""Lens-derived ABCD maps and sampled complex-field propagation (SI internally)."""
import math

import numpy as np


def validate_geometry(value):
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"version", "left", "right"} or value["version"] != 1:
        raise ValueError("Invalid optical arm geometry")
    result = {"version": 1}
    for side in ("left", "right"):
        arm = value[side]
        if not isinstance(arm, dict) or set(arm) != {"mirror_mm", "lenses"}:
            raise ValueError("Invalid " + side + " arm")
        mirror = arm["mirror_mm"]
        if isinstance(mirror, bool) or not isinstance(mirror, (int, float)) or not math.isfinite(mirror) or not 0 < mirror <= 100000:
            raise ValueError("Mirror distance must be positive and at most 100000 mm")
        if not isinstance(arm["lenses"], list) or len(arm["lenses"]) != 2:
            raise ValueError("Each arm needs two lens slots")
        lenses = []
        for item in arm["lenses"]:
            if not isinstance(item, dict) or set(item) != {"type", "axis", "position_mm", "focal_mm"}:
                raise ValueError("Invalid lens geometry")
            if item["type"] not in ("spherical", "cylindrical", "none") or item["axis"] not in ("slow", "fast"):
                raise ValueError("Invalid lens type or axis")
            for name in ("position_mm", "focal_mm"):
                v = item[name]
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                    raise ValueError("Lens values must be finite numbers")
            if item["type"] != "none" and (not 0 < item["position_mm"] < mirror or not .001 <= abs(item["focal_mm"]) <= 100000):
                raise ValueError("Active lenses must lie before the mirror and have nonzero focal length")
            lenses.append(dict(item))
        active = [p["position_mm"] for p in lenses if p["type"] != "none"]
        if len(active) == 2 and abs(active[0]-active[1]) < 1e-8:
            raise ValueError("Active lenses must have distinct positions")
        result[side] = {"mirror_mm": float(mirror), "lenses": lenses}
    return result


def matrices(geometry, side, axis="slow"):
    arm = geometry[side]
    lenses = sorted((l for l in arm["lenses"] if l["type"] != "none"), key=lambda l: l["position_mm"])
    matrix = np.eye(2)
    def leg(items, start, end):
        nonlocal matrix
        position = start
        for l in items:
            matrix = np.array([[1, abs(l["position_mm"]-position)*1e-3], [0, 1]]) @ matrix
            if l["type"] == "spherical" or l["axis"] == axis:
                matrix = np.array([[1, 0], [-1000/l["focal_mm"], 1]]) @ matrix
            position = l["position_mm"]
        matrix = np.array([[1, abs(end-position)*1e-3], [0, 1]]) @ matrix
    leg(lenses, 0, arm["mirror_mm"])
    one_way = matrix.copy()
    leg(reversed(lenses), arm["mirror_mm"], 0)
    return one_way, matrix


def midpoint_mm(geometry, chip_length, group_index):
    left, right = (geometry[s]["mirror_mm"] for s in ("left", "right"))
    optical = (left+right+group_index*chip_length)/2-left
    if optical < 0:
        return optical
    if optical > group_index*chip_length:
        return chip_length+optical-group_index*chip_length
    return optical/group_index


class ABCDOperator:
    """Precomputed linear map of arbitrary complex samples, not a Gaussian fit.

    For A != 0 use chirp * scaling * padded angular-spectrum propagation.
    A large-B map, or A near zero, uses the Collins diffraction integral.
    Fields outside the finite input/output windows are not renormalized back in.
    """
    def __init__(self, matrix, x_in, x_out, wavelength):
        self.abcd = np.asarray(matrix, dtype=float)
        self.x_in, self.x_out = np.asarray(x_in), np.asarray(x_out)
        a, b, c, d = self.abcd.ravel()
        if not np.isfinite(self.abcd).all() or not np.isclose(a*d-b*c, 1, atol=1e-7, rtol=1e-7):
            raise ValueError("Optical ABCD map is not finite/symplectic")
        n = len(x_in)
        dx, do = x_in[1]-x_in[0], x_out[1]-x_out[0]
        k = 2*np.pi/wavelength
        source_extent, target_extent = max(abs(x_in)), max(abs(x_out))
        # Quadrature is safe when the Collins chirps are well sampled.
        well_sampled = (abs(b) > 1e-15 and
            2*np.pi/(wavelength*abs(b))*max(dx*(abs(a)*source_extent+target_extent), do*(abs(d)*target_extent+source_extent)) < .5)
        if abs(a) < .05 or well_sampled:
            if abs(b) < 1e-15:
                raise ValueError("Degenerate optical transform")
            phase = np.pi/(wavelength*b)*(a*x_in[None, :]**2-2*x_out[:, None]*x_in[None, :]+d*x_out[:, None]**2)
            operator = dx/np.sqrt(1j*wavelength*b)*np.exp(1j*phase)
            self.method = "Collins integral"
            # Input samples represent a band-limited field, not periodic replicas
            # of its Fourier transform outside the represented angular band.
            if abs(a) < .05:
                operator[np.abs(x_out/(wavelength*b)) > .5/dx] = 0
        else:
            distance = b/a
            # Allow the represented angular spectrum to expand without wrapping.
            required = max(4*n, math.ceil((2*target_extent/abs(a)+2*abs(distance)*wavelength/(2*dx))/dx)+2*n)
            padded = 1 << (required-1).bit_length()
            if padded > 8192:
                raise ValueError("ABCD propagation needs an excessive padding grid; adjust geometry or lateral sampling")
            start = (padded-n)//2
            x0 = x_in[0]-start*dx
            wave = 2*np.pi*np.fft.fftfreq(padded, dx)
            embedding = np.zeros((padded, n), complex)
            embedding[start+np.arange(n), np.arange(n)] = 1
            spectrum = np.fft.fft(embedding, axis=0)
            phase = np.exp(-.5j*distance*wave**2/k)
            # Anti-alias demagnification on the receiving grid; it is a numerical
            # band limit, never an amplitude renormalization or physical aperture.
            phase[np.abs(wave/a) > np.pi/do] = 0
            evaluate = np.exp(1j*np.outer(x_out/a-x0, wave))*phase
            operator = (evaluate @ spectrum)/padded/np.sqrt(complex(a))
            operator *= np.exp(.5j*k*c/a*x_out**2)[:, None]
            self.method = "padded angular spectrum + scaling"
        self.operator = np.ascontiguousarray(operator)
        self.output_phase_step = abs(k*c/a*target_extent*do) if abs(a) >= .05 else abs(k*d/b*target_extent*do)

    def apply(self, field):
        return np.asarray(field) @ self.operator.T


def mirror_grid(matrix, x_in, wavelength):
    a, b = matrix[0]
    dx = x_in[1]-x_in[0]
    half = 1.15*(abs(a)*len(x_in)*dx/2+abs(b)*wavelength/(2*dx))
    width = max(len(x_in)*dx, 2*half)
    return (np.arange(len(x_in))+.5-len(x_in)/2)*width/len(x_in)
