# Provisional numerical backend

Solver identifier: `traveling-wave-normalized-4`. This documents exactly what is
implemented so early numerical outputs are not confused with experimental predictions.

## State and sampling

Two complex128 arrays `plus[z,x]` and `minus[z,x]` hold slowly varying envelopes.
One float64 array `carriers[z,x]` holds the shared normalized excited fraction N.
The gain/absorber mask is defined by orientation; the contact transition is rounded
to whole longitudinal cells and has no artificial Fresnel reflection.

Δz = total chip length / nz; Δt = ng Δz/(c K), K=temporal_substeps.
For K=1 (default), one step advances each envelope by one cell. For K>1,
material interactions occur at nz section-center planes separated by K exact
sample delays; each plane's carrier state is still updated at every fine Δt. Diffraction uses the Fourier multiplier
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
τa(V)=τa(4.8 V)(4.8 V/V)². Recovery inputs accept zero and remain unchanged in
configuration/checkpoint files; both backends use max(input, 1e-9 ps) for the gain
time and the absorber reference time before applying the voltage scaling. This is
a numerical floor, not a measured recovery time. They are exposed in Setup so they can be replaced by measured
curves; a sweep of voltage currently tests these assumptions, not a calibrated device.

Noise has independent PCG64 streams for initialization and for each propagation
direction, derived through NumPy SeedSequence. Ongoing complex Gaussian increments
scale with √(K Δt) and √N (K=1 in the reference scheme). Their amplitude is phenomenological, without an absolute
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

For legacy configurations without `optics_geometry`, spatial arm propagation is a restricted free B transform followed by a C quadratic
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

Within a running round trip, updates contain only scalar progress (step, completed
and fractional round trips, simulated time), status and target. They construct no
snapshot and carry no graphical arrays over the worker queue. A boundary graphical
snapshot is published after each completed round trip; the final/pause boundary
publishes full analysis. Output power continues to be accumulated by the solver.
Boundary preview maps have at most 160 × 128 display samples, with matching axes;
the solver grid and all propagated fields retain the requested resolution.

The server caches the last graphical frame and assigns an opaque revision token.
The browser polls with `since_snapshot`, so unchanged graph data is omitted rather
than repeatedly serialized/transferred; scalar updates do not redraw canvases.
A new connection can fetch the last boundary frame. Unconditional API inspection
still returns the cached snapshot alongside the separate current scalar progress.
Intermediate fast boundary frames may be coalesced by polling. Reset/load/paused
analysis also create revisions, even if the numerical step does not change.

Full spectra, RF, autocorrelation and compression are evaluated when paused or
explicitly requested while paused, and cached by integration step and compressor
GDD. Running snapshots retain the previous analysis with its original step/GDD and
are labeled deferred in both the API and client. Full-resolution maps return when
paused. Checkpoint/export snapshots use full analysis. Cheap spatial profiles and
second-moment accumulators continue to be collected without temporal FFT analysis.

- Full-window output trace, strongest-feature FWHM, local maxima over 30% of peak.
- Optical spectrum from the complex output field, summed incoherently over x.
- RF spectrum: 0–1 GHz, from actual output intensity over the latest 100
  completed round trips (fewer during startup), mean-subtracted and Hann-windowed.
  At 215 MHz cavity repetition, 100 RTs span about 465 ns: 2.15 MHz bin spacing;
  the Hann window broadens spectral peaks beyond that spacing. This short record
  cannot establish narrow RF linewidths. The UI reports record length, bin spacing
  and the last included RT. RF analysis retains the existing pause/request cadence.
  Every frequency bin in 0–1 GHz is sent to the chart without display downsampling.
  RF intensity is reduced once per RT to approximately one stored sample per
  1,000 solver samples. Groups are smaller on coarse grids to keep stored spacing
  at most approximately 50 ps (or the solver dt if already larger). Three causal
  moving-average stages precede equal-duration bin averaging, suppressing aliases;
  cumulative sums keep collection O(N). Fractional boundary bins include the
  remainder without irregular timestamps. Filter tails continue across RTs and
  checkpoints. This is a finite-response detector approximation, not an ideal
  anti-alias filter: at 50-ps bins attenuation at 1 GHz is about 0.14 dB and causal
  delay is about 100 ps. The solver and all other traces retain their original dt.
  Previous full-rate ten/100-RT checkpoints are reduced chronologically on import;
  unavailable pre-record filter history starts at zero. They then accumulate more.
  The scalar intensity history is checkpointed; older checkpoints collect fresh
  history upon continuation. No additional complex-field history is retained.
- Periodic intensity autocorrelation of the full-resolution single-RT output
  record. No automatic deconvolution.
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

The optional `c-fftw-cpu-12` engine executes the same discrete model and time grid
in C, using up to six OpenMP threads by default for large grids (bounded by the
reported CPU count). FFTW3 handles transverse transforms; NumPy still refills the
delayed arm's overlap-save caches.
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


## Optional delay-only arm experiment

Configuration `arm_mode="full"` retains the original operators and mirror loss.
`arm_mode="delay_only"` bypasses **both temporal phase and amplitude filtering**,
B/C transforms, and the assumed 0.5% mirror loss. It uses direct circular-buffer
copies rather than transforming an identity operator. Arm delay buffers have their
full physical lengths; no FIR center delay is subtracted. Thus external delays
plus the two diode transits still equal the configured cavity round trip.

The left returning envelope is the stored outgoing envelope exactly. The right
output is √output_fraction times its delayed envelope; the right returning envelope
is √(1−output_fraction) times that same envelope. No additional propagation phase
or free-space diffraction is applied. Diode diffraction and material phase/gain
updates remain enabled. This is an intentional timing experiment, not a complete
physical free-space propagation model. Bypassing the filter also removes the
prototype's lumped optical bandwidth constraint and can change pulse formation.

Both numerical backends implement this mode. The C interface is ABI 12, backend
`c-fftw-cpu-12`; rebuild the library after updating. The configuration is saved in
checkpoints; old configurations without the field default to full arms. There is
no conversion of an existing populated full-arm history into a delay-only run:
choose the mode before Start new run. Mirror profiles use unchanged outgoing
fields as proxies in bypass mode; angular/M² transforms are diagnostic only.


## Concurrent noise and diode propagation

Profiling the previous C engine at nz=600, nx=32 attributed approximately 52% of
stepping time to Gaussian sampling/packing, 28% to local carrier/field updates,
15% to diode FFTs, 5% to noise addition/edge handling, and under 1% to diagnostics
(delay-only arms, four threads; rounded fractions depend on machine/load).

The optimized engine overlaps independent work. With at least three actual team
threads, threads 0 and 1 each own one complete PCG64 noise stream; the remaining
threads update disjoint z-planes and execute the same lateral Fourier multiplier.
The two field directions at a plane share a small FFTW plan with their original
separation in memory. Only FFT execution runs concurrently; plan creation happens
before entering parallel regions. New-array FFTW execution uses disjoint arrays;
odd lateral counts request unaligned plans to accommodate alternating row alignment.

All old plus/minus samples remain untouched during carrier/plane propagation.
An explicit barrier ensures every plane has read its neighbors and the noise
buffers are complete before the fields are replaced. Separate real/imaginary
noise blocks avoid an intermediate packing pass. Postprocessing reconstructs the
same complex Gaussian increments, normalizes the FFT, adds noise and damps edges.
Small grids run serially; one/two-thread teams use sequential work-sharing phases.

No physical term, diagnostic accumulation, random draw, spatial cell or time step
is omitted. The compiler uses `-fno-math-errno` because the solver does not inspect
libm errno; fast-math/reassociation/finite-only assumptions are not enabled, and
explicit non-finite checks remain active. The equations and checkpoint format are
unchanged. A backend/environment revision records possible FFT evaluation-order
differences from prior binaries. Tests verify numerical reference agreement,
RNG-state identity, bitwise same-version checkpoint replay and identical results
across tested thread counts, including odd lateral FFT sizes.


## Independent temporal sampling and material sections (experimental)

Let M=nz and K=temporal_substeps (integer 1..64). The time step is ng*L/(c*M*K).
The field at each material plane is mapped through the local complex-gain factor
and a lateral Fourier diffraction step over Δz=L/M. Incoming fields use the
upstream plane's output K fine samples earlier. The carrier equation uses the
latest local fields and advances by Δt, as in the reference scheme. Histories
`plus_history` / `minus_history` have shape [K,M,nx] for K>1; p/m remain the latest
[M,nx] plane fields used in diagnostics. For K=1 histories are empty and the
original recurrence is retained. This is an approximate thin-section/delay split,
not substepping of all fine spatial interaction cells.

The two facet half-section transits contribute K samples per arm visit. Reading
outgoing plane fields on the next discrete step already accounts for one; arm
storage includes K-1 additional samples beyond the external delay. Thus the
physical roundtrip delay is exactly

    2*(M-1)*K + (Dleft+K) + (Dright+K) = 2*M*K + Dleft+Dright.

FIR center-delay subtraction is unchanged. Impulse tests verify return at exactly
the configured roundtrip step for K=1/2/5/10. Analytic linear-medium tests verify
the full complex gain/phase and Fourier-mode diffraction over the chip. Noise
variance per section is weighted by K, compensating fewer injection planes at a
fixed fine temporal interval. The numerical edge factor is raised to K for the
same attenuation per transit. Noise normalization is still phenomenological;
this does not establish continuum grid-invariant semiconductor noise physics.

For fixed lateral resolution, reference work scales like Nt*M with M proportional
to Nt as Δt is refined: roughly O(Nt^2). Delayed sections permit fixed M and O(Nt*M)
work (including the common nx*log(nx) diffraction factor). This is the diode
stepping bound; arm filtering and final temporal diagnostics retain their own FFT
costs. Delay memory still
scales with the retained temporal samples. Reducing M changes spatial accuracy;
fast timing alone is not validation. Published characteristic/delay-algebraic
section methods motivate this direction:
https://www.nature.com/articles/s41598-018-38183-1
Our lumped coefficient/exponential/Fourier split is a separate approximation;
the cited semiconductor quantum-dot material model is not implemented here.

A controlled nonlinear 10-ps single-pass test gives output-intensity trace L2
errors relative to 600×1 of 0.136% (300×2), 0.271% (200×3), 0.541% (120×5),
and 1.212% (60×10), all at matching Δt≈0.09729 ps. These numbers validate only that
fixture, not long-term startup, collision stability, high chirp, narrower pulses,
or transverse modes. `scripts/check_section_convergence.py` reproduces it.
The original K=1 remains the default and a reference for further refinement.

Schema-3/version-4 checkpoints preserve the histories and ring phase through the
absolute step number. Old v2/v3 data default to K=1 and require no fabricated
section histories. New restores validate shape/dtype/finiteness and ensure C
contiguity; array ownership is retained without an unconditional extra copy.
Application checkpoints use ZIP_STORED NPZ (larger files, no compression latency);
compressed NPZ remains supported for reading and explicit Python save calls.


### Captured moments inside the diode

The diode view defaults to up to three strong moments from the last completed
round trip. At every updated field time the engine sums |E+|²+|E−|² over all x,z
cells. On the fixed uniform grid this ranks the spatial intensity integral (an
energy proxy in normalized units); it is not a calibrated optical power and
contains no coherent interference cross term. No carrier or RNG feedback occurs.

To bound memory, each short temporal bin (~167 ps, 5 cm in vacuum) retains its
strongest score and simultaneous forward intensity, backward intensity and carrier
fraction maps. At the RT boundary, candidates are sorted by score; up to three
are selected with at least 100 mm/c ≈333.56 ps separation, including across the
circular RT seam. The absolute maximum is exact; secondary picks are approximate
because each bin retains only one candidate. No pulse or collision is guaranteed
by this ranking. Zero fields produce no captured moments. Sampling of total score
is every dt; the candidate-bin width is NOT the sampling time resolution.

The C engine collects row scores during the existing update loop and copies maps
only when a bin record increases, without per-step Python calls. Memory scales as
O((bins+3)*3*nz*nx); selected maps are sent only in the usual boundary/final graphical
frames. Running previews spatially subsample captures just like current maps.
The selector controls both directions, carriers and the lateral slice together;
optical maps share a color scale. The original instantaneous current/end state
remains selectable. Every event reports exact integration step/time and directional
scores. Captures are not time-averaged lateral diagnostics or output-coupler traces.

The optical maps extend one chip length into each arm. The additional plot
regions assume clear air next to each facet. At distance d, the outgoing envelope
uses the facet at t−d/c and the incoming envelope uses it at t+d/c. Free-space
paraxial diffraction propagates the outgoing samples forward and the incoming
samples backward from their respective facet planes. The timestamps account for
the half-section transit between a facet and its nearest material plane.
Late incoming samples can be read from the existing arm buffer and filter state
without advancing the solver. No arm optics are inferred from this diagnostic. Unavailable samples
show as gaps, including where the estimated arm ends short of the displayed
region. Carrier maps and moment ranking cover the chip.

Exterior plots use up to 128 longitudinal cells per side and the solver's
lateral grid. The diagnostic facet ring stores complex64 samples and uses
linear time interpolation. It thins the recorded time grid when necessary to
fit the memory estimate, with a maximum ring budget of 64 MB. The extra optics
are computed for selected captures and graphical snapshots, with no solver
feedback or new per-step Python callbacks in the C engine.

Checkpoint extensions retain partial candidate bins, completed maps and timestamps
without altering the solver equation version. New files have 27 archive entries,
including the facet history and completed exterior maps. Previous formats remain
readable. Old checkpoints start collecting upon continuation;
a restore partway through an RT waits for the next wholly observed RT before
publishing moments. Native ABI is 9. Rebuild and restart before using this version.


### Independent Gaussian optical geometry bench (2026-12-06)

The Optics test bed is client-only and uses `optics-model.js` (pure math) plus
`optics.js` (UI/SVG). Editing the test bed does not change a running solver. The explicit staging workflow
added on 2026-12-09 connects its geometry to new simulations (see below). Slow
and fast are spatial axes of one astigmatic beam, not orthogonal polarization
states. Each axis and arm launches an independent M²=1 Gaussian waist at its
facet. The guided region inside the chip is shaded and untraced.

All optical lengths in the model are millimeters; vacuum wavelength is converted
from nm and source radius from µm. For source half-angle θ in radians, w0=λ/(πθ),
zR=πw0²/λ, q0=i zR. Angle input can mean full or half angle; in waist mode θ is
derived instead. Physical aperture width/height do not automatically determine w0
or truncate the beam. In particular the initial 30° full fast divergence implies
~2.59 µm Gaussian diameter at 1064 nm, not a 1 µm diameter. These quantities need
experimental interpretation; the UI flags the mismatch, rather than imposing
incompatible ideal-Gaussian inputs.

Air travel over d uses q→q+d; a thin lens uses 1/q→1/q−1/f. Radius is
w²=(λ/π)|q|²/Im(q); the envelope is ±w at 1/e² peak intensity. Every lens has a
position from its own facet, focal length and type. Spherical lenses act on both
axes, cylindrical on the selected powered axis, and removed lenses are identities.
Active lenses are sorted by position. Negative focal lengths are supported.
Each arm is traced to the flat mirror and back through the lenses in reverse
order, using positive travel distances in the returning propagation frame. The
flat mirror contributes identity in unfolded coordinates, not q-conjugation;
a diverging beam does not automatically retrace itself. Round-trip matrices
multiply those propagation/lens operations in order; results are not asserted to
be resonator eigenmodes or proof of stability/mode matching.

SVG longitudinal positions use a shared physical axis centered in the diode;
left/right facets are −L/2 and +L/2. Beam widths are analytic Gaussian radii sampled
along each segment, with adaptive points near real waists and Rayleigh ranges.
Transverse enlargement is stated numerically; equal-mm drawing mode is available.
Symbols for lenses do not imply a measured clear aperture. Hover reports the
nearest plotted sample, not an exact continuous probe. Separate optical settings
persist in localStorage (`diodesim.optics.v1`) and separate optics JSON files.

Limitations: scalar paraxial ideal thin lenses in air, centered normal-incidence
flat mirrors, no high-NA/vector corrections, aberrations, finite clear apertures,
clipping loss, facet refraction or astigmatic source-waist offsets. No intra-chip
propagation, gain, grating dispersion or automatic cavity eigenmode calculation.
Large fast-axis angles are explicitly approximate. Reference for Gaussian width,
divergence and lens conventions: [Edmund Optics Gaussian beam propagation](https://www.edmundoptics.com/knowledge-center/application-notes/lasers/gaussian-beam-propagation/).


#### Arm timing, one-way matrices and pulse meetings (2026-12-06)

Each arm trace now retains `oneWayMatrix` at the air-side mirror plane, before
return propagation; existing `matrix` remains the complete air-side facet→mirror→
same-facet map. They include free segments and all active lenses for that axis.
For future SI integration, B[m] = B[mm]/1000 and C[m⁻¹] = 1000 C[mm⁻¹]; no such
integration is performed here. Gaussian q at the mirror agrees with applying the
one-way matrix; the returning q agrees with the full round-trip map.

Let aL,aR be the respective positive facet-to-mirror air distances, L the chip
length, ng the independently editable diode group index, c=0.299792458 mm/ps.
Geometrical arm return delays are 2aL/c and 2aR/c; one-way arm times are a/c.
The chip transit is ng L/c and full cavity period T=2S/c, where
S=aL+ng L+aR is the group-optical distance between mirrors. Changing ideal thin
lens position or focal length at fixed mirror position changes matrices but not
these axial delays. Lens thickness, air-index correction, glass/coating/grating
and gain-dependent group delays are outside this model.

For two persistent equal-speed pulse centers separated by fT in the unfolded
cavity ring (0<f<1), folding the ring at its mirrors yields physical meetings at
group-optical positions s=fS and s=(1−f)S measured from the left mirror. They merge
at S/2 when f=0.5. This is a kinematic assumption, not a predicted pulse phase or
simulation result. User explicitly requested adjustable spacing, rather than a
fixed half-round-trip assumption; 0.5 remains only an initial editable example.
The two locations for f≠0.5 alternate during circulation; ordering the table by
position does not specify the first collision time without an absolute phase.

The conversion to physical z, with diode center0, is piecewise:
- s<aL: z=−L/2+s−aL (left arm).
- aL≤s≤aL+ng L: z=−L/2+(s−aL)/ng (chip).
- s>aL+ng L: z=L/2+s−aL−ng L (right arm).
Facet cases are labeled explicitly. With equal-spacing f=0.5 and a meeting inside
the chip, z=(aR−aL)/(2ng). Large arm asymmetry moves the midpoint outside the chip;
the position is not clipped to a facet. Pink dotted lines mark predicted meetings
in both axis views, subject to the chosen longitudinal viewport.

Version-1 optics files without timing parameters receive ng=3.5 and f=0.5 without
resetting their lens/mirror settings. These optics-file defaults are browser-side; explicit staging is required to use
the geometry in a new simulation.


### Geometry-derived arm propagation (2026-12-09)

The optional configuration `optics_geometry` contains version 1, left/right
`mirror_mm`, and two lens slots per arm (`type`, powered `axis`, `position_mm`,
`focal_mm`). Positions are outward from each facet. Backend validation accepts the
prescription, rather than client-computed matrices. `arm_optics.py` composes the
slow-axis matrices independently in SI: free P(d), thin L(f), reversed lens order
on the return leg, flat mirror identity in the unfolded coordinate convention.

For geometry-linked runs:

- Arm air return delay: `tau_side = 2 mirror_mm / c`, rounded independently to dt.
- Full discrete period: `(left_steps + right_steps + 2 nz K) dt`; ng controls chip
  group delay and effective_index still controls diffraction inside the chip.
- Ideal frequency: `1 / [2(d_left + d_right + ng L)/c]`; the entered legacy
  frequency and collision location no longer control timing.
- Reported nominal collision is the half-period optical midpoint, measured from
  the left facet in the solver. It does not enforce pulse count or separation.

`ABCDOperator` applies a linear map to arbitrary complex samples. For nonzero A,
use the exact paraxial decomposition into propagation over B/A, coordinate scaling
by A, and quadratic phase `exp(i k C x² / (2A))`, including `1/sqrt(A)` amplitude.
Zero-padded angular-spectrum propagation is evaluated directly at the scaled
coordinates to construct a fixed dense operator. Padding covers the represented
angular spectrum; it is bounded to avoid excessive allocations. A near-zero A or
well-sampled large-B map uses Collins quadrature instead:

`Uout(x) = dx / sqrt(i lambda B) sum_xi Uin(xi)
 exp[i pi (A xi² - 2 xi x + D x²)/(lambda B)]`.

This is a sampled linear canonical transform, not Gaussian-q replacement. Temporal
filtering commutes with these time-independent spatial maps and remains in the
block arm cache. No per-pulse or per-sample power renormalization is applied.
Projection onto a finite facet grid and represented bandwidth can lose power;
this includes numerical truncation and must be distinguished from physical soft
filtering by window/Nx convergence. Scaling includes an anti-alias bandwidth
limit. Quadratic output phase sampling is checked and warnings are exposed.

Each mirror uses its one-way operator on an independent wider uniform x grid
estimated from the input position and represented-angle ranges. Intensity profiles
and second moments use that channel's x and kx; the array length remains Nx.
The window is the outgoing-facet samples for the reported round trip projected
onto the mirror, not a separately retarded mirror record. No placement of a
fraction of the lumped temporal filter before the mirror is invented. All lenses
are ideal, infinite-aperture, achromatic thin lenses. Grating angular dispersion,
lens glass/coating group delay, and exact coupler-plane propagation are absent.

`temporal_filter_enabled=false` bypasses only the left temporal GDD/bandwidth
filter. `arm_mode=delay_only` retains geometry-derived delays but bypasses all arm
spatial/temporal operators and mirror loss as before. Slow-axis-only integration
was confirmed by the user; fast-axis source/geometry and assumed pulse spacing
stay in the workbench. Noise initialization and spontaneous pulse count stay free.

New-run staging copies wavelength, group index, total chip length (preserving the
current gain/absorber ratio), and horizontal stripe width. Geometry persists in
configuration exports and checkpoints. Deterministic operators are reconstructed
on load; no new checkpoint arrays/schema are required. Old files lacking geometry
and temporal-filter flags use legacy timing/maps and the prior enabled filter.
ABI 7 adds independent channel coordinates and mirror operators. Near-diode air
reconstruction stops before the first active lens instead of falsely extending
free propagation through it. Collision-position sweeps reject linked geometry
because that old input no longer changes the physical delays.

Verification covers JS/Python matrix agreement, complex Gaussian amplitude/phase
and width, linearity, imaging parity, Fourier-plane maps, measured impulse transit
time, C/Python trajectories, checkpoint continuation, and browser staging/new-run
behavior. Finite-grid convergence and experimental calibration remain essential.


### Requested diode movies (2026-12-10)

`animation.py` implements temporary recordings, separate from checkpoints and
solver state. `/api/record` arms the next *complete* RT; a request mid-RT finishes
that RT first. At the selected RT's starting boundary, the worker writes one
uncompressed checkpoint. It runs normally to the ending boundary, freezes the
live solver there, and uses the existing separated `capture_events` to identify
up to three centers. User confirmed the same 10 cm separation, temporary storage,
and clipping at RT boundaries. Secondary-center ranking remains approximate as
described in the existing captures section; the strongest center is exact.

For center step p and h=floor(50 ps/dt), record the inclusive interval
`[max(start,p-h), min(end,p+h)]`, with the exact boundary state included if needed.
There is no temporal or spatial decimation. `Recording.build` restores the seed
into an independent solver, attaches a `FrameSink`, and advances only as far as
the latest selected window. It stores `|E+|²`, `|E-|²`, and normalized carrier
population at each selected step. The extra replay is only for explicit requests;
it does not advance or consume random numbers from the live solver. This relies
on deterministic same-environment checkpoint continuation, already tested for
both native and reference backends.

ABI **8** adds record_count and four pointers: inclusive range starts, lengths,
frame offsets (int64), and a float32 disk-mapped output `[frames,3,nz,nx]`. A single
zero-count branch is the only added native per-step work in ordinary runs. During
replay C writes directly after committing each time step; Python's reference
engine samples at the same point. The starting seed frame is recorded separately.
All calculations/fields stay complex128/float64; float32 is used only for movie
presentation. A constant per-clip optical maximum avoids artificial flicker.

The worker's `recording` status means the live simulation is frozen while replay
is building. Further mutation commands are rejected during that stage; safe
progress/HTTP service remains responsive at existing callbacks. Ready metadata
contains axes, windows, frame counts and sample interval, but no movie arrays.
`GET /api/recording/frame?id=...&clip=...&frame=...` serves one binary float32 frame.
It validates recording identity and indices; replaced IDs cannot access new data.
Playback/scrubbing does not change any simulation state. Only diode charts redraw
per movie frame; the browser cache is limited to at most 8 frames / about 16 MB
(except a single larger frame). Slider step=1, with monotonically guarded requests
and cancellation to prevent stale scrub responses. Playback advances one stored
frame per tick and waits for each load; it never skips simulation time samples.

The server owns a temporary-directory root so shutdown cleans up even if a busy
worker must be terminated. A new request or state replacement removes the old
movie; ordinary Continue retains it. Saved checkpoints/configurations do not
contain movie data. Storage upper bound is `3*(2*ceil(50/dt)+1)*(5*nz+8*near_cells)*nx*4` bytes,
with an 8 GB cap plus a free-space check including checkpoint overhead. RAM must
also accommodate the temporary replay solver. Carrier maps remain
synchronized rather than showing the end-of-RT carrier state during playback.


#### Surroundings in requested movies (scope correction, 2026-12-10)

User clarified that animation should cover the same complete view as individual
snapshots: the diode plus one chip length of air on either side. After replay,
`Recording.build` calls the existing `nearfield.reconstruct(replay, step)` for
every movie sample. The facet-trace ring covers the selected RT; incoming samples
beyond replay end are obtained from already-determined arm previews, using the
same retarded-time, diffraction and lens limits as static snapshots. No new field
solver is introduced, and no live simulation steps are added.

Exterior intensity frames are float32 disk maps `[frames,2,2*near_cells,nx]`,
with at most 128 longitudinal samples per side as in full static snapshots.
API binary layout is now the original `[3,nz,nx]` diode maps followed by
`[2,2*near_cells,nx]` exterior forward/backward maps. Metadata exposes `near_shape`
and `near_field` (z positions, samples per side and facet trace dt). Unavailable
rows remain NaN in binary and become null in the client, producing the same gray
regions as snapshots. Per-clip color limits include both diode and air intensities.
The ordinary lateral slice operates in either surrounding air region while playing.
Movie sample spacing remains the finest solver dt; exterior field accuracy still
reflects the existing facet trace stride, interpolation and finite lateral window.

Budgets/UI estimates and ready byte counts include both files, and cleanup closes
both maps. Near-field reconstruction is only done for explicitly requested clips;
ordinary runs/polling do not acquire additional movie work or arrays. This change
requires a server restart and browser refresh, but no C/ABI change (still ABI 8).


### Phase maps and phase-preserving captures (2026-12-14)

The beam-map selector displays intensity only (default), phase only, or both,
independently of the carrier chart. Both directions use wrapped envelope phase
`phi = arg(E) mod 2pi`, including the surrounding air. The optical carrier has
already been removed from these solver envelopes. A fixed phase reference/color
wheel is used across times and directions; no per-frame phase alignment, unwrapping
or fitted wavefront is imposed. Absolute global phase is arbitrary, but the stored
relative phases are preserved.

`phase.js` defines cyclic HSL colors (0 and 2pi identical), blended toward white
with `weight=sqrt(clamp(I/(Iref*f),0,1))`. The user adjusts f (default .1 =10%).
Iref is the same shared optical reference as intensity maps, including exterior
fields and per-clip maxima, with the existing fixed-scale override respected.
Zero light is white, and unavailable phase stays gray. A shared legend marks
0, pi/2, pi, 3pi/2 and 2pi. Radio/fade preferences are browser-local only.

Strong-moment candidates now preserve `capture_fields[bins,2,nz,nx]` and
`capture_completed_fields[3,2,nz,nx]` in complex64. C copies fields only when the
existing intensity-candidate score improves, avoiding per-step atan2 in ordinary
runs. `near_completed_fields[3,2,2*near_cells,nx]` retains reconstructed complex64
air fields. Snapshot JSON exposes wrapped phase arrays alongside existing intensity
arrays, with matching preview/full-resolution selection and unavailable-row masks.
`nearfield.reconstruct(...,complex_fields=True)` returns the propagated complex
fields before magnitude squaring, sharing the same timing/diffraction calculation.
No field evolution or material equation changes were made.

Checkpoint schema3/solver version4 remains; the three new diagnostic arrays make
30 entries in current archives. Original core capture/near arrays remain optional
for old-format import. Separate phase start/RT provenance prevents invented phase
in old intensity-only captures; current fields can still be inspected, and a new
complete RT restores full phase captures. Validation checks shapes/dtypes, finite
candidate fields and phase provenance. Extra capture memory is included in the
600 MB state budget.

ABI **9** extends the pointer table to43: entry41 is complex64 candidate fields,
entry42 is optional float32 movie phase output. Field arrays and calculations stay
complex128/float64. Requested movies save two additional phase planes at every
stored dt; only requested replay does the per-cell phase calculation. Exterior
phase derives from reconstructed complex fields at each movie time. Binary frame
layout is: `[3,nz,nx]` diode intensities/carriers, `[2,2*near_cells,nx]` exterior
intensities, `[2,nz,nx]` diode phases, `[2,2*near_cells,nx]` exterior phases, all
float32. Metadata supplies phase shapes/range/reference. Budget, disk cleanup and
browser cache counts include the added phase files; recording cap remains8 GB.

Verification covers known complex wavefronts and global offsets, captured phases
versus fields/intensities, Python/C agreement, old/new checkpoint continuation,
all diode/exterior movie phase frames, cyclic colors and low-intensity fading.
Browser coverage includes radio modes, fade setting, persistence, phase in movies,
responsive/large-text layout and standard workflow regression.


Local diode diagnostic rings retain three lateral probes at every dt. Each stores
simultaneous total center-plane intensity and gain-/absorber-center N after the
field/carrier update, at nearest grid cells. The shared N remains the normalized
prototype population. Total beam intensity here is |E₊|²+|E₋|², without an optical
interference term. Changing probes while paused does not alter dynamical state.
A single rolling RT of float32 diagnostic data is checkpointed. Plot reduction
preserves extrema on a common time grid and is independent of the solver grid.


The two end-mirror diagnostics also accumulate |FFT(E_mirror)|²/Nx for every
time slice, using spectra already available for transverse moments. An ideal
external P(0.1 m)L(f=0.1 m)P(0.1 m) system has matrix [[0,f],[-1/f,0]]. Its
normalized screen intensity is the shifted accumulated spectrum with physical
axis X=λf*fftfreq(Nx, dx_mirror). Separate left/right mirror pitches are used.
Both screen and mirror profiles represent the same completed RT; partial initial
runs are labeled by the existing diagnostic convention. This introduces no
intracavity transmission/loss or new propagation delay. Arbitrary coupling
percentage and Fourier normalization factors cancel under individual peak
normalization. Coherent temporal averaging would be incorrect for this camera.
Only slow-axis scalar intensity is modeled; no unique phase retrieval is implied.


Operating-parameter changes on Continue are discrete parameter quenches at an RT
boundary. Only gain_current_a, absorber_bias_v, output_fraction, grating_gdd_ps2,
gain_recovery_ps and absorber_recovery_ps may change. Carrier/field state is not
reinitialized, so it responds dynamically to the new pump, recovery and absorption
rates. Spatial/temporal grids, external optics and physical arm delays remain fixed.
A GDD change rebuilds the left FIR and re-expresses its retained chronological raw
stream using the new pure-delay/history split. Derived filtered cache is invalidated.
Any newly needed prehistory older than retained storage is zero-filled and reported;
this can create a numerical switching transient. No claim of exact time-varying
material/grating dynamics during the instantaneous change is made. Updated active
configuration and boundary change history are checkpointed for continuation.

The isolated single-pulse bench uses the same Python/C traveling-wave update and
ABCD/FIR arm maps, with noise amplitude zero and explicit gain/absorber/passive
switches. Disabled material sections have BOTH their stimulated carrier rate and
optical interaction coefficient zero; their carrier-induced phase factor is also
off. Pump/recovery still establishes the no-light biased steady state. Passive
off removes output extraction, mirror/internal/out-of-stripe/edge attenuation
and temporal Gaussian amplitude filtering, retaining GDD and spatial operators.
Standard simulations default to all three switches enabled. Optional checkpoint
metadata retains these switches for deterministic solver replay; ABI12 adds the
native lossless flag without adding persistent arrays to main checkpoints.

The pulse bench can seed one rightward/leftward pulse or two opposing pulses.
For the pair, each Gaussian/HG complex seed has its own duration, transverse mode,
center and energy. Each is normalized against unique numerical residence cells
before addition into the same fields/histories. A second solver or carrier state
is not created. Seeds retain the deterministic facet-reference phase convention;
same-branch envelope overlap near mirrors can change the combined energy through
coherent cross terms, which are preserved and reported rather than renormalized.
Opposite material directions still couple through shared population saturation
under the existing intensity-sum law; this adds no coherent carrier grating or
new collision physics. Single-pulse legacy direction definitions remain accepted.

The test's physical-z lineout folds each arm ring at its mirror, assigns outgoing
and returning samples to the corresponding traveling direction, and interpolates
directional intensity onto a shared physical grid before addition. Material
histories fill each section transit at dz/K spacing; the K−1 compensated arm
samples are assigned to the two facet half-section transits at the material group
velocity. Air samples use c. The lateral sample retains the existing arm-reference
profile convention; no local lens-to-lens reconstruction is introduced. The result
is C(|E+|²+|E−|²) in W/µm without an optical-fringe cross term, centered at L/2 and
clipped to the requested range and modeled mirrors. Extrema-preserving transport
reduction follows summation. This readout never modifies fields or RNG state.
The immutable initial residence-intensity map is folded through the same geometry
at the selected x/range for a fixed starting-shape overlay, with separate bounded
sampling and a shared absolute power-density scale.

Paired sweep final-pulse diagnostics use full unique-residence power P(t)=
C*dx*sum_x|E|² before display reduction. Up to64 strongest local maxima above
1e-8 of the global peak are checked for disjoint half-maximum lobes; dark/CW
signals have no bounded pulse. Three accepted lobes mark the requested pair
ambiguous. For two resolved lobes, minima in the two circular gaps partition all
samples exactly once. Pulse energy is dt*sum(P) in each basin, including any
background. FWHM uses the selected-x intensity in the basin with interpolated
nearest half-maximum crossings, retaining null if unavailable there.

Pair assignment matches final traveling direction to initial direction, including
the outgoing/returning half of each arm. Final peak z uses the same material/arm
folding as the physical chart but does not determine identity. A single survivor
fills the slot matching its direction; multiple candidates in the same direction
are ambiguous. This labels directions rather than tracking pulse history through
mirror reflections. Each ratio uses its assigned initial pulse's configured
energy. Null/ambiguous slots remain
null in JSON and appear as dashes in the optional per-pulse summary columns.

A test's scalar energy estimate sums unique residence samples in its two material
traveling branches and two arm rings. Each material direction stores
(nz−1)*K+1 unique samples; each arm stores pure_delay+floor(FIR_length/2), including
K−1 entry compensation. The total is exactly Nt. Duplicate p/m for K>1, unused
terminal histories, FIR overlap older than the center compensation, and filtered
caches are not additional photons. Scale*sum(|E|²)*dx*dt maps to provisional pJ
when scale is W/(µm·a.u.) and dt is ps. This is a discretization diagnostic, not
an exact electromagnetic energy including dispersive filter storage. No discrete
carrier–photon balance is claimed. Lossless identity-delay and zero-GDD unitary
propagation tests conserve this estimate to roundoff. A changing lateral window
or finite FIR can expose other numerical effects that require convergence tests.


## Output unit convention

Configuration power_density_scale=C defaults to1 W/(µm·a.u.) and defines a
vertically integrated lateral power density C|E|². Power sums include lateral
pitch dx exactly once; integrating watts with dt in ps gives pJ directly. Overview
and output diagnostic temporal curves use physical-conversion watts, output energy
metrics/history pJ. Energy is extracted output over a cavity window (all pulses).
Normalized legacy diagnostics remain exported alongside the new power namespace.
The scale is serialized in configuration, not a native state coefficient: changing
it does not change ordinary propagation, carriers, RNG, diffraction or loss. A
fixed-pJ test uses it to normalize the initial field. This convention does not
calibrate material saturation or enforce carrier–photon conservation.
