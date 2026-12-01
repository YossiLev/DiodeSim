# Provisional numerical backend

Solver identifier: `traveling-wave-normalized-3`. This documents exactly what is
implemented so early numerical outputs are not confused with experimental predictions.

## State and sampling

Two complex128 arrays `plus[z,x]` and `minus[z,x]` hold slowly varying envelopes.
One float64 array `carriers[z,x]` holds the shared normalized excited fraction N.
The gain/absorber mask is defined by orientation; the contact transition is rounded
to whole longitudinal cells and has no artificial Fresnel reflection.

Δz = total chip length / nz; Δt = ng Δz/c. One time step advances each envelope
by one cell in its propagation direction. Diffraction uses the Fourier multiplier
exp(−i kx² Δz / (2 k₀ neff)). A padded periodic lateral domain has an absorbing
edge; this is a numerical boundary, not a hard slit in the laboratory cavity.
Out-of-stripe material has an assumed 3 mm⁻¹ loss and no pump.

Field magnitudes and saturation strengths are normalized, not SI-calibrated. The
power diagnostic is proportional to ∑x |E|² Δx. The field normalization still needs
the actual vertical mode/confinement and saturation calibration.

## Local carrier law

Let I = |E₊|² + |E₋|². There is **no interference term** in this backend.

- Gain: dN/dt = (p−N)/τg − I N/Sg, where p = current/(current + 1 A).
- Absorber: dN/dt = −N/τa + I(1−N)/Sa.

The frozen-field population step is integrated analytically, preserving 0 ≤ N ≤ 1.
Both directions share that population. The gain coefficient is gg(N−0.3), with an
assumed transparency fraction 0.3; absorption is −qa(1−N). Mid-step populations
determine the local complex field multiplier. Internal loss and an amplitude–phase
factor are included phenomenologically. This is not a semiconductor Bloch model.

The **assumed**, unmeasured bias laws are qa(V)=qa(4.8 V) V/4.8 V and
τa(V)=τa(4.8 V)(4.8 V/V)². They are exposed in Setup so they can be replaced by measured
curves; a sweep of voltage currently tests these assumptions, not a calibrated device.

Noise has independent PCG64 streams for initialization and for each propagation
direction, derived through NumPy SeedSequence. Ongoing complex Gaussian increments
scale with √Δt and √N. Their amplitude is phenomenological, without an absolute
spontaneous-emission normalization or a continuum grid-invariance guarantee.

## External arms

Each arm has a circular field-history buffer with no material cells. Round-trip
sampling is rounded to an integer and the resulting actual frequency is reported.
The external delay sum plus two chip transits equals that full round trip.

For two equally spaced pulses, let optical coordinate s(z)=ng z within the chip,
extended in air outside its ends, and chip optical length S=ng L. The nominal
optical-midpoint control uses Dright−Dleft = 4[s(z)−S/2]/c. It holds total delay fixed.
It does **not** force pulses to exist, enforce their separation, or fix their actual
collision location. All those remain outcomes.

Spatial arm propagation is a restricted free B transform followed by a C quadratic
phase. Its ray matrix is [[1,B],[C,1+BC]], not an arbitrary user-supplied ABCD matrix.
The return operation includes assumed 99.5% mirror power reflection. The right arm
returns √(1−output_fraction) of the pre-extraction field and records
√output_fraction in the output channel. Exact coupler-plane propagation is not known.

The left arm uses a Gaussian spectral-amplitude filter and quadratic spectral phase
H(ω)=exp[−ω²/(2σ²) − i GDD ω²/2]. Its discrete impulse is centered and shifted into a
causal FIR. Filter length covers an estimated ±6 characteristic impulse widths
(minimum 65 taps, maximum 8,193); its center delay is subtracted from pure storage
delay so the arm delay budget stays consistent. Finite support, sampled bandwidth,
and the lumped treatment require convergence checks.

The FIR is evaluated by overlap-save FFT convolution in blocks of at most 1,024
samples. A block looks ahead only into values already stored in the pure-delay
buffer, and its size never exceeds that buffer. The valid convolution outputs
therefore require no unknown future input and add no physical delay. The preceding
L−1 delayed samples form the overlap; the contaminated circular-convolution prefix
is discarded. The fixed transverse B transform is batched over the same block.
Tests compare against the original direct FIR with complex kernels, feedback,
wrapped rings and block boundaries, including the 3,103-tap fine-grid filter.

Version-3 checkpoints store pending block outputs and their read indices, as well
as raw delay/filter histories, so a resumed block is bitwise reproducible in the
same environment. Version-2 checkpoints are imported with empty block caches and
an explicit warning: FFT summation changes floating-point order relative to the
old direct filter, though the implemented linear operator and delay are preserved.

## Diagnostics

Running updates use lightweight snapshots at most once every two seconds (plus
control-command updates). Output power is maintained incrementally; no temporal
FFT, autocorrelation or compression is recomputed in this path. Spatial preview
maps have at most 160 × 128 display samples, with matching coordinate arrays;
the solver grid and all propagated fields stay at the requested resolution.

Full spectra, RF, autocorrelation and compression are evaluated when paused or
explicitly requested while paused, and cached by integration step and compressor
GDD. Running snapshots retain the previous analysis with its original step/GDD and
are labeled deferred in both the API and client. Full-resolution maps return when
paused. Checkpoint/export snapshots use full analysis. Cheap spatial profiles and
second-moment accumulators continue to be collected without temporal FFT analysis.

- Full-window output trace, strongest-feature FWHM, local maxima over 30% of peak.
- Optical spectrum from the complex output field, summed incoherently over x.
- RF spectrum from the mean-subtracted output power; one round-trip record has
  approximately 215 MHz resolution and cannot establish narrow RF linewidths.
- Periodic intensity autocorrelation of that record. No automatic deconvolution.
- External quadratic-phase compression as postprocessing only.
- Lateral profiles integrated over the last completed round trip, or the partial
  record before the first completion. Each profile is normalized to its own peak.
- Facet input/output channels are distinct. Mirror channels use symmetric half-arm
  map proxies; the output is referred to the right diode plane. Far field is the
  transverse Fourier angular spectrum of that output, labeled in mrad.
- Optional M² uses accumulated unnormalized second moments of the complex fields:
  M²=2√[Var(x)Var(kx)−Cov(x,kx)²]. It includes temporal mixture covariance, rather
  than averaging M² values of individual slices. Far-field M² equals the corresponding
  output channel's value under the ideal Fourier transform. Sampling/tail truncation
  can invalidate any numerical value; the Gaussian unit test is not convergence
  evidence for an arbitrary laser state.

## Missing physics before research conclusions

The crucial coherent collision grating N₂ is absent. So are explicit polarization,
energy-resolved carriers, diffusion/current spreading, residual facet feedback,
measured complex susceptibility, calibrated vertical confinement, thermal lensing,
and the full spatial–spectral transfer of the grating/telescope optics. These need
equations, parameters, validation, and likely acceleration before interpreting
results as the actual experiment.

Relevant model hierarchy references from the physics discussion:

- [Traveling-wave semiconductor formulation](https://www.wias-berlin.de/people/radziuna/PAPERS/nusod02summary.pdf).
- [Microscopic occupations, polarization and carrier grating in a quantum-well model](https://arxiv.org/html/1707.01582v1).
  That device is not assumed to be the user's bulk diode; it illustrates distinctions
  between state variables and approximation levels.


## Native CPU execution

The optional `c-fftw-cpu-1` engine executes the same discrete model and time grid
in C, with four OpenMP threads by default for large grids. FFTW3 handles batched
transverse transforms; NumPy still refills the delayed arm's overlap-save caches.
The server, temporal analysis, and persistence remain Python. There is no GPU code.

`advance_roundtrips(n_roundtrips=1)` is one engine call for the full requested
increment. A callback every 64 completed steps exposes synchronized arrays/arm
indices for live progress and worker commands. Live execution uses one round trip
per batch; pause keeps its existing round-trip-boundary semantics. No pulse window,
physical cell, lateral mode, or material process is dropped to obtain the speedup.

Native noise uses NumPy's linked `random_standard_normal_fill` and the existing
PCG64 bit-generator pointers while holding their locks. It preserves each stream's
real-then-imaginary draw order and consumes the same number of random variates.
Bit-generator state remains in the ordinary checkpoint. Builds are matched to the
active NumPy version. FFTW and fused scalar material arithmetic change floating-
point evaluation order relative to NumPy; numerical equivalence is tested within
tolerance rather than claiming cross-engine bitwise trajectories. Same-engine
checkpoint continuation, including partial arm blocks, is tested bitwise. The
backend and FFTW version are recorded in checkpoint environment metadata; loading
with a different environment warns without discarding the state.
