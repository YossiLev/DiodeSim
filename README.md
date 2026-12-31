# DiodeSim

A local Python server and HTML/JavaScript research client for a broad-area,
two-section semiconductor laser in an external cavity. The original static design
remains in `Design/`; the working application is in `diodesim/`.

**Current status:** working application and an uncalibrated numerical backend.
Plots come from evolving arrays, not prerecorded curves. This is not yet a validated
model of the experiment or its coherent colliding-pulse mechanism.

## Run

Python 3.10+ and NumPy are required. If they are already available, from the project
directory run:

```bash
python3 -m diodesim
```

Open **http://127.0.0.1:8765**. Stop the server with Ctrl+C. It binds to localhost.
The application needs no Node build step, CDN, or internet connection.

For a fresh environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
python -m diodesim
```

Options:

```bash
python3 -m diodesim --port 8766 --data-dir /path/to/saved-runs
```

The default data directory is `.diodesim/runs/`, relative to the launch directory,
and is ignored by Git. Each saved run has a complete `.npz` checkpoint and a JSON
snapshot/provenance sidecar. Nothing is sent to an external service.

Pause keeps a state in worker memory. Save a checkpoint before stopping the server.
Sweep queues are not yet persisted across server restarts; completed jobs have
individual saved checkpoints.

## Optional C calculation engine

The native CPU engine runs a complete round-trip increment inside one C call.
It handles local material/field updates, diffraction, noise sampling, arm ring
updates, output recording, and spatial moments. Python retains arm-filter FFT
block refills, diagnostics, checkpoint storage, and the server. No GPU is used.

On macOS, use Apple Clang from the Xcode Command Line Tools and install the
libraries with `brew install fftw libomp`. Use Homebrew and Python for the same
CPU architecture. On Linux, install a C compiler supporting OpenMP and the FFTW3
double-precision runtime (`libfftw3.so.3`). Build using the **same Python
environment as the server**:

```bash
source .venv/bin/activate
python -m diodesim.build_native
python -m diodesim
```

Restart an existing server to load the build. The UI identifies **C / FFTW CPU
engine**. Compatible builds are selected automatically. Without a compatible
build, Python remains available. Rebuild after changing NumPy, moving computers,
or editing the C engine. The generated binary is not committed. No additional
Python packages are needed.

Use `DIODESIM_BACKEND=c` to require the compiled engine and report an error if it
is unavailable; `DIODESIM_BACKEND=python` selects the reference implementation.
`DIODESIM_THREADS` selects 1–32 threads (default: up to 6, limited by the reported
CPU count); small grids run serially. On large grids, two threads generate the
independent noise streams while the remaining threads update and diffract diode
planes. Four or six threads are good starting points on this six-core machine.

```bash
DIODESIM_BACKEND=c python -m diodesim
python scripts/benchmark_engine.py --backend c --nz 1200 --nx 32 --n-roundtrips 1
```

From Python: `solver.advance_roundtrips(n_roundtrips=1)` advances one complete
increment. Larger increments are supported. The live worker calls C once per
round trip and services progress/control callbacks every 64 completed steps, so
Pause is acknowledged during the calculation and stops at the round-trip boundary.
Sweeps retain their existing 64-step control chunks using the same C engine.

Earlier engine measurements with Python 3.12.3, NumPy 2.5.5, FFTW 3.3.10 and four threads (before the pipelined engine below):

| Calculation | Python | C |
| --- | ---: | ---: |
| One full round trip, nz=40, nx=32 | 1.49 s | 0.445 s |
| 512 steps, nz=1200, nx=32 | 2.67 s | 0.801 s |
| One full round trip, nz=1200, nx=32 (95,615 steps) | not timed | 150.6 s |

These timings exclude full snapshot analysis and are not promises for other
computers or configurations. The roughly 3.3× comparison uses matching workloads;
the fine-grid complete-round-trip number is an actual run, not an extrapolation.
Native/reference results agree within floating-point tolerance; checkpoint replay
is bitwise exact on the same tested backend/environment. Switching backend or
FFT/NumPy version can change roundoff and is reported on checkpoint load.

## Delay-only arm speed test

In **Experiment setup → External arms → External-arm calculation**, select
**Speed test: delay and output coupling only**, set longitudinal cells to **600**
(Δt ≈ 0.09729 ps for the default chip), then click **Start new run**. The active
mode is reported in the overview notice and saved in configurations/checkpoints.
The full optical model remains the default. Continue preserves the current mode.

This test bypasses arm GDD, the lumped spectral-amplitude filter, both B/C maps,
and mirror loss. Each complex lateral field returns exactly after its original
arm delay. The right return still extracts the configured output power fraction.
Diode diffraction, gain/absorber dynamics, phase response and noise are unchanged.
Mirror diagnostic proxies simply show the outgoing fields in this mode; output
far-field and M² diagnostics still require transverse FFTs.

```bash
source .venv/bin/activate
python -m diodesim.build_native
DIODESIM_BACKEND=c python -m diodesim
# Independent timing, without starting the server:
python scripts/benchmark_engine.py --nz 600 --nx 32 --arm-mode delay_only
```

The optimized engine runs noise sampling concurrently with carrier/field updates
and row-wise diffraction. At nz=600, nx=32 (Δt ≈ 0.09729 ps), completed round-trip
tests took **21.11 s with delay-only arms** and **21.32 s with full arms**, using
six threads. Earlier runs used about 38 seconds with four threads. Matching
1,024-step tests improved from 0.861 s to 0.544 s at four threads, and 0.448 s at
six threads (medians of three tests). A completed nz=1200, nx=32 delay-only RT
(Δt ≈ 0.04864 ps, 95,615 steps) took **89.54 s** with six threads.
These are engine timings without full snapshot analysis; speed depends on hardware/load and does not make long runs
instantaneous. At 21.11 seconds/RT, 1,000 RT extrapolates to about 5.9 hours;
1,000 RT were not run. Arm bypass itself still makes little difference.

Rebuild the C library and restart the server after updating. The new backend is
`c-fftw-cpu-12` (ABI 12). The earlier pipelined-engine timings above used the
reference single-sample section scheme; the optional section-delay algorithm below
can reduce work further. Existing checkpoint states load with an environment
warning. Same-version checkpoint continuation remains bitwise reproducible in the
tested environment.

The one-cell-per-time-step diode scheme performs about 918 million material-cell
updates per RT at this grid. Halving Δt doubles both diode cells and time steps,
roughly quadrupling the work. The next major targets are the diode algorithm,
separating temporal and longitudinal resolution where justified, and GPU execution.

## Experimental section delays: lower time-resolution scaling cost

The reference scheme (`temporal_substeps=1`, default) ties every material cell to
one time sample. It needs roughly four times the work when Δt is halved, because
both spatial cell count and time samples double. The optional delayed-section
scheme keeps a fixed number of material planes, retaining fine temporal histories
between them. Its diode stepping work grows approximately linearly with time-sample count **at a
fixed material grid**. This changes the longitudinal numerical approximation and
requires spatial convergence checks; it does not make a coarse grid equivalent to
an arbitrarily fine one.

After restarting, use **Experiment setup → Numerical**:

| Setting | ~0.1 ps test | ~0.05 ps test |
| --- | ---: | ---: |
| Lateral cells | 32 | 32 |
| Longitudinal material sections | 120 | 120 |
| Time samples per section transit | 5 | 10 |
| Actual Δt, default chip | 0.09729 ps | 0.04864 ps |

Click **Start new run**. Continue preserves the existing scheme. The overview
prominently identifies experimental section delays. Keep the same Δt while refining
sections, e.g. 120×5 → 200×3 → 300×2 → 600×1. Fine temporal samples are retained;
carrier/gain/phase/diffraction interactions are lumped at the material planes.

Completed-RT measurements on this machine (six threads, snapshots excluded):

| Δt | Reference grid, time | Delayed sections, time |
| --- | --- | --- |
| 0.09729 ps | 600 sections × 1: 21.1 s | 120 × 5: **4.67 s** |
| 0.04864 ps | 1200 sections × 1: 89.5 s | 120 × 10: **9.29 s** |

The corresponding 120×5 run with full arm optics took **5.09 s**. These compare
different material resolutions at matching temporal resolution. They are not
claims of identical long-term laser dynamics. A deterministic 10-ps nonlinear
single-pass check differed from 600×1 by 0.54% in output-intensity trace L2 at
120×5; refinement to 300×2 reduced that error to 0.14%. Exact delay and linear
complex gain/diffraction tests also pass. Long-run collision/mode-locking and
material-grid convergence still need validation for each operating point.

```bash
.venv/bin/python scripts/benchmark_engine.py --nz 120 --temporal-substeps 5 --arm-mode full
.venv/bin/python scripts/check_section_convergence.py
```

The approach is inspired by the separation of spatial sections and temporal
sampling in [published delay-algebraic laser modeling](https://www.nature.com/articles/s41598-018-38183-1).
This prototype uses its own lumped complex-gain/Fourier split; it does not reproduce
that paper's quantum-dot material equations or claim its validated accuracy.

Checkpoints now include section histories (schema 3, solver version 4). The
application writes uncompressed NPZ for lower latency; files are larger. A measured
50.6 MB stored checkpoint loaded in 0.034 s versus 0.176 s for its 36.0 MB compressed
version; saving took 0.043 s versus 1.139 s. These are storage timings, excluding
final graphical analysis and browser rendering. Python users can retain compressed
storage with `solver.save(path, compressed=True)`. Restore also skips generating
fields that will immediately be replaced and avoids redundant array copies. Both
storage forms, and old v2/v3 checkpoints, load without pickle.

## First run

1. Leave the default coarse grid for a quick workflow check. Choose one or a few
   round trips and click **Start new run**. This applies the draft configuration
   and initializes fields from noise, with no prescribed pulses or Gaussian mode.
2. **Continue** advances the current state by the entered additional round trips.
   **Pause** stops at the next round-trip boundary. Automatic limits preserve state.
3. Inspect **Inside the diode** and **Output diagnostics**. Before a full cavity
   window has been recorded, the output history is partly zero.
4. Save a checkpoint while paused. Continue, or restore the checkpoint and continue
   again. Download/import the checkpoint to transfer a run between computers.
5. Change the draft seed or click **Regenerate seed** for a new realization.
   Continuing a paused run preserves all existing random streams.

Saving a configuration records settings and a seed for restarting from noise.
Saving a checkpoint additionally records fields, material variables, delay and
dispersion histories, accumulated diagnostic moments, integration step, and all
random-generator states. Exact replay is tested on the same backend and numerical
environment; bitwise equivalence across different NumPy/FFT versions or future
CPU/GPU backends is not promised. Version-2 checkpoints can be imported into the
current version-4 solver, with a roundoff/replay warning. Version-3 checkpoints
are also accepted with their reference settings. Other incompatible solver
checkpoint versions are rejected.

Setup edits are a **draft** and do not silently modify an existing run. Diode
orientation can be reversed before starting a new run. Physical left/right facet
labels stay fixed.

## Implemented

- Python HTTP/JSON server; independent numerical worker process, responsive UI.
- Forward/backward complex fields on an x–z grid; local shared carrier populations.
- Diffraction, normalized saturation/recovery, carrier-dependent phase, noise startup.
- Delayed arm returns, power extraction, restricted B/C spatial maps, and a causal
  finite-impulse temporal filter for lumped bandwidth and left-arm GDD.
- Numerical pulse train, optical/RF spectra, autocorrelation, external-GDD analysis,
  lateral profiles, optional second-moment lateral M², and diode maps/slices.
- Local save/load/import/download checkpoints; configuration and trace JSON export.
- One-dimensional sweeps with repeated seed realizations in a separate process;
  checkpoint each completed job, pause/resume/stop, result export.
- Side-by-side saved-run comparison with configuration differences and common axes.

The client clearly identifies assumptions. Mirror profiles are symmetric half-arm
map **proxies**, and the output is referred to the diode plane. Facet channels and
the output angular spectrum are computed separately. Accurate laboratory camera
planes require the actual optical prescription.

## Numerical model and limits

During a round trip, the worker sends only scalar round-trip/time progress about
once every two seconds (plus control acknowledgements). It constructs no graphical
snapshot during those updates. A graphical frame is published at each completed
round trip, and a final frame with full temporal analysis when the requested
increment finishes or a manual pause reaches its boundary. Fast round trips may
be coalesced by the browser's one-second polling interval.

The browser sends its `snapshot_revision` as `/api/state?since_snapshot=...`;
unchanged graphical data is omitted entirely from the response and the browser
keeps its old plots without redrawing them. An initial connection retrieves the
latest cached graph frame once. Plain `/api/state` remains a complete inspection
endpoint; its snapshot may lag the separate live `progress` values while running.
Heavy temporal diagnostics (spectra, autocorrelation, external compression) refresh
when paused and are then cached. The Diagnostics view identifies their original
analysis round trip. Running boundary maps are downsampled for display only;
paused maps, checkpoints and the numerical grid keep full resolution.

External-arm dispersion uses buffered overlap-save FFT convolution, without adding
physical delay. Pending filter blocks are included in checkpoints. No extra Python
dependency is needed for these optimizations. After updating, restart the server
and reload the browser; save a checkpoint first to retain an existing run.

See [MODEL.md](MODEL.md) for equations, units, approximations, and missing physics.
Material coefficients are editable **provisional assumptions**, not fits to the
thesis. Optical power and energy are in normalized units. Carrier state is an
excited fraction, not a calibrated density in m⁻³.

The default 40 × 32 diode grid gives Δt approximately 1.459 ps and approximately
3,187 samples per cavity round trip. It is intentionally too coarse for a reliable
1 ps pulse calculation. At nz=1,200, Δt is about 0.049 ps and the calculation
is substantially more expensive even with the C engine. The app reports resolution and estimates main-state memory;
temporary arrays and JSON snapshots require additional memory. It rejects excessive
allocations and unresolved contact regions, but passing validation does not establish
physical or numerical convergence.

No coherent carrier grating, explicit material polarization, carrier transport,
calibrated semiconductor gain/absorption spectrum, thermal response, or coupled
spatial–spectral grating propagation is implemented yet. Consequently this
version cannot establish the proposed coherent collision mechanism or predict the
experimental pulse duration. Pulse-count diagnostics are local maxima above a
threshold, not an automatic declaration of mode locking.

Sweep metrics use the final cavity window; no stationary averaging is assumed.
Ordered continuation scans, two-axis sweeps, measurement import, and arbitrary
snapshot playback are later features. The static designs show some of those future
controls; the working client does not present them as implemented.

## Structure and acceleration

```text
diodesim/
  config.py       Immutable validated configuration and derived grid/delays
  solver.py       Numerical state, advance(), diagnostics, portable checkpoints
  native/engine.c Native time loop, FFTW diffraction, NumPy RNG sampling
  native_backend.py  ctypes adapter; Python owns checkpointable arrays
  build_native.py Build optional C engine with the active Python environment
  worker.py       Process lifecycle, commands, sweep execution, state events
  server.py       Local HTTP API and asset serving
  web/            HTML/CSS/JavaScript client; canvas charts, no framework build
tests/            Numerical, persistence, API/process and optional browser checks
Design/           Original static UI concepts
PROJECT_NOTES.md  Experimental context, decisions, and project handoff
```

`TravelingWaveSolver.advance_roundtrips(n_roundtrips=1)` is the batch interface;
`advance(steps)` supports partial increments. Both dispatch to the selected engine.
The native adapter passes pointers to contiguous arrays without copying the main
state. The Python implementation remains a numerical reference and fallback.
Both engines share the checkpoint contract and provisional physical model.

The HTTP server uses Python's standard library for this local first version. A
framework is not needed to run it; the API and worker boundary can be retained if
we later adopt one.

## Checks

```bash
python3 -m pytest -q
node --check diodesim/web/app.js  # optional JavaScript syntax check
```

Tests cover propagation delay, orientation, shared population response, zero-noise
behavior, normalized-population bounds, Gaussian M², exact checkpoint continuation,
input validation, HTTP controls, pause boundaries, and a small sweep. They validate
these numerical/software properties; they do not validate the experimental physics.

`tests/browser_smoke.py` is an optional real-Chrome integration check, using
`websocket-client` and a Chrome debugging endpoint at port 9222. It exercises the
actual browser controls, portable checkpoint import, M², navigation, comparison,
and a sweep. It is not required to start the app.


### Optical geometry test bed and simulation integration

Open **06 · Optics test bed** to investigate slow (horizontal) and fast (vertical)
Gaussian beam propagation independently of the running simulation. Each arm has
editable mirror distance and two lens slots (spherical, cylindrical with selectable
powered axis, or bypassed), with positions measured outward from its own facet.
The source controls include wavelength, chip length, physical opening dimensions,
and per-arm/per-axis divergence or waist radius. Full-angle and half-angle
interpretations are selectable; beam outlines mark ±w at 1/e² intensity.

Solid filled envelopes show outgoing light; dashed orange envelopes show the
flat-mirror return. Whole-cavity and facet-region views support equal-mm geometry
or explicitly enlarged transverse scales. Beam-size readings and round-trip ABCD
matrices are available below the drawings. The test bed stores its own settings
in the browser. Valid edits automatically update Experiment setup; **Start new run**
applies them to the simulation. Running fields and Continue retain their geometry.
**Download configuration + optics** saves `diodesim-setup.json` containing versioned
`config` and complete `optics` objects. **Load configuration** accepts combined files,
legacy flat configurations, and partial JSON, preserving omitted fields. Separate
optics download/load remains available; Load optics also updates Setup immediately.
See HOW_TO_RUN.md for file examples and shared-field precedence.

This is an ideal paraxial thin-lens investigation, with facet waists and M²=1.
Physical opening dimensions and Gaussian mode diameter are distinct. The large
fast-axis divergence can exceed the regime for accurate paraxial predictions;
model limits and opening/mode-size mismatches are displayed in the tab.

Verify the standalone model with `node tests/optics_model.js`. With a temporary
server and Chrome debugging endpoint, `python3 tests/browser_optics.py` checks
controls, independence from simulation state, storage, geometry, large text and
narrow-screen layouts. See MODEL.md for conventions.


The optics results also include separate left/right facet-to-mirror-to-facet
travel times and both one-way and round-trip ABCD matrices for each transverse
axis. These matrices include the configured lenses, with B in mm and C in mm⁻¹.
Timing uses ideal on-axis air travel; lens glass/coating delays are not included.
An independent diode group index sets the chip transit time and cavity period.

**Pulse spacing / cavity round-trip time** is adjustable (strictly between 0 and
1). Geometry alone cannot determine this spacing. The initial 0.5 example gives
one meeting point at the group-delay midpoint between mirrors; other spacings can
give two meeting locations. The test bed reports positions inside the chip or
outside either facet and marks them in both drawings. These are kinematic
predictions for two circulating pulses, not measurements from the simulation.
The pulse-spacing assumption and Gaussian source controls remain confined to the
test bed; numerical pulses still emerge from noise.


For a geometry-linked run, each arm delay is `2 × mirror distance / c`, rounded to
one simulation time sample. The cavity frequency is derived from these two delays
and two chip transits. The old frequency/collision and B/C inputs are disabled.
The solver propagates the arbitrary complex **slow-axis field** with the full
facet-to-facet ABCD matrix. Mirror profiles use the separate facet-to-mirror map
and a wider lateral grid. Fast-axis geometry remains a test-bed calculation.

Staging also copies wavelength, group index, total chip length (preserving the
setup's gain/absorber length ratio), and horizontal stripe width. The left-arm
temporal grating/filter is retained by default; its checkbox allows bypassing it
while keeping spatial optics active. The delay-only speed-test mode still bypasses
all arm optics. Old configurations/checkpoints retain their legacy arm model.

Mirror averages project the outgoing-facet samples of the displayed round trip
onto the mirror. They are referenced to that facet time window, rather than a
separately delayed mirror-time record. Lens glass delay, finite lens apertures,
and spatial–spectral grating coupling remain unmodeled. Lateral sampling warnings
flag wavefront resolution; refine the grid/window before trusting M² or loss.

Rebuild the native backend with `.venv/bin/python -m diodesim.build_native`, restart
the server, and refresh the browser after this update. The C interface is ABI 12.


### On-demand diode pulse animation

In **Inside the diode**, choose **Record on next roundtrip** above the forward
intensity card. During a run this finishes the current round trip, records the
next complete one, and pauses automatically. From a paused round-trip boundary it
runs and records the next round trip directly. The requested round trip overrides
the previous run target. **Pause** cancels an armed recording.

The three existing strongest, separated moments define movie centers (same 10 cm
minimum separation and candidate-ranking method as snapshots). Each clip covers
up to 50 ps before/after its peak, clipped at the round-trip boundaries, with every
solver Δt and every diode grid cell retained. Edge times fall on existing samples
inside the requested ±50 ps interval. Forward/backward intensities and carrier
population are synchronized. Both optical maps include one chip length of air on
each side, matching the snapshot view. Gray marks unavailable field data; lens
limits and facet-trace sampling are the same as the snapshot reconstruction.

Once ready, choose a moment and **Play beam intensity**, or scrub with the slider
and **Previous/Next frame**. The selected frame appears in the ordinary diode maps
and lateral slice; playback does not advance the simulation. Playback visits every
frame, slowing down for transfer/rendering as needed. **Return to snapshots**
restores the usual chart selection. A shared optical scale is fixed across each
clip, unless you explicitly selected the chart's existing fixed-scale option.

Only requested runs incur recording work. A temporary checkpoint and deterministic
replay extract those short windows after the live run pauses; this adds roughly a
round trip of computation for that request without changing its fields or noise
streams. Float32 display frames are disk mapped and fetched individually, with a
small browser cache, rather than put in polling snapshots. Large fine grids can
require gigabytes of temporary storage; an estimate appears before recording.
The 8 GB recording budget and available disk space are checked before arming.
Recordings are replaced by a new request, cleared by new-run/load/import, and
removed on server shutdown. They are not included in saved checkpoints.

This feature uses native ABI **9**. Rebuild with
`.venv/bin/python -m diodesim.build_native` and restart the server after updating.


### Intensity and envelope phase maps

In **Inside the diode**, the **Intensity only / Phase only / Both** radio controls
apply to both beam directions. Both shows a separate intensity and phase image
for each direction. The view also works during movie playback and includes the
same surrounding air regions as the intensity snapshot.

Phase is the wrapped argument of the complex slowly varying field envelope, in
0–2π radians. The optical carrier oscillations are factored out; these images
show the simulated envelope wavefront/chirp rather than submicron optical fringes.
The cyclic legend has the same color at 0 and 2π, with a fixed reference across
frames. There is no automatic phase subtraction or per-frame phase reset.

Low-intensity phase fades toward white; zero intensity is white, while unavailable
data stays gray. **Full phase color above … % of reference intensity** adjusts the
fade threshold (default 10%). The reference is the shared intensity scale, including
surrounding air and the existing fixed-scale option. View/fade preferences stay in
the browser and do not affect simulation configuration or fields.

Current-state phase is always available. New strongest-moment captures preserve
complex fields, and new movies preserve phase at each stored frame. Old checkpoint
captures containing only intensity cannot supply their past phase: choose Current
state or continue through a complete round trip. Checkpoints now retain capture
phase; the C interface is ABI 12. Rebuild, restart the server, and hard-refresh after
updating. Phase display remains subject to the solver's spatial/temporal resolution
and near-field reconstruction limits.


### Local diode time traces

Output diagnostics includes three full-round-trip plots at selectable lateral
positions (defaults 0, +80, −80 μm). Each overlays total intensity |E₊|²+|E₋|²
at the diode midpoint (solid teal, left axis) with shared carrier population N
at the gain midpoint (dashed blue) and absorber midpoint (dashed orange), using
a fixed 0–1 right axis. The nearest represented grid cells and their actual
coordinates are reported; no interpolation or averaging over the stripe is used.

Pause, edit the three x values and press **Apply probe positions**, then Continue
for one complete RT. This clears only the diagnostic traces; it preserves the
physical state and RNGs. New runs restore default probes; checkpoints preserve
positions and partial/full records. Older checkpoints start collecting fresh.
The charts cover the most recent calculated RT (or the available partial record),
not the three frozen capture moments. Samples are simultaneous post-step states,
stored at every solver dt as float32 display values. Browser transport retains
per-bin minima/maxima on a common time axis to keep narrow pulses visible.

Storage is 36 bytes per time step for all three probes, capped at 7.2 MB by the
current 200,000-sample RT limit. Ordinary progress polls still carry no chart data.
The C loop samples probes directly with constant work per time step. This feature
requires native ABI 12: rebuild, restart the server and hard-refresh the browser.


### End-mirror Fourier screens

Select Left mirror or Right mirror under Output diagnostics → Normalized lateral
intensity. The solid teal profile is the mirror intensity; dashed orange is the
intensity on a hypothetical external screen reached by 100 mm of free space,
an ideal f=100 mm lens, then another 100 mm of free space. This passive diagnostic
has ABCD matrix [[0,f],[-1/f,0]], so screen position is X=λfνₓ for mirror spatial
frequency νₓ. Both curves use positions in µm on the same axis, and each is
normalized to its own peak. The hypothetical weak transmission does not alter
cavity fields, delays or losses, and cancels out of normalized profiles.

Screen intensity is calculated from each complex mirror field and then averaged
over the same RT as the mirror profile. It is not a Fourier transform of the
mirror intensity, nor a transform of the coherent time-averaged field. The
existing mirror-plane FFTs are reused; this adds no native-loop FFT or callback.
It is phase-sensitive but does not uniquely reconstruct mirror phase. This is
a slow-axis scalar paraxial diagnostic with ideal unlimited lens/screen apertures;
finite mirror sampling limits represented screen extent and resolution. Mirror
planes follow the active geometry or the existing legacy midpoint proxy.

Checkpointed screen profiles and partial sums preserve the averaging window.
Older files wait for a newly calculated complete RT; no historical screen data
is fabricated. Native ABI 12 is required; rebuild, restart and hard-refresh.


### Changing operating parameters on Continue

While paused, edit any of these six marked Setup fields and click **Continue**:
gain current, reverse-bias magnitude, output power fraction, grating GDD,
gain recovery, and absorber recovery (the reference value at 4.8 V). The pending
changes notice lists the edited fields. Continue applies only these values to the
active configuration and advances the existing simulation; it preserves diode
fields/carriers, random streams, time, grid, optics and arm delays. Other draft
changes still require Start new run. Invalid values reject the whole update and
do not advance the simulation. Existing callers omitting updates retain the
previous Continue behavior. Checkpoints preserve the new values, filter state
and the step/time/old/new change history (`parameter_changes`).

Gain/bias/recovery changes affect subsequent carrier dynamics, without resetting
N to a new equilibrium. Output fraction changes at the output-coupler interaction.
GDD changes rebuild the left-arm FIR, discard only its derived filtered cache,
and remap the retained raw history and in-flight buffer to the new compensated
filter length, preserving geometric/group delay. If a longer impulse window needs
older raw samples no longer retained, only that missing history prefix is zero
filled; the UI reports its sample count and time extent. This introduces a filter
transient; it is not an exact reconstruction of unavailable past fields. Changing
to a shorter window needs no missing-history padding. GDD remains inactive if the
run uses delay-only arms or bypasses the temporal filter. This does not switch
those modes. No C rebuild is required for this feature; restart and refresh.

### Independent pulses test bench

Menu07 creates a separate, noise-free test state from the current Experiment
setup and Optics editors on every Create/reset. Start new run is not required. Optics supplies current lenses/mirrors, wavelength, group
index, chip length (preserving Setup gain/absorber ratio) and stripe width. Setup
supplies grid/material parameters and the arm bypass mode; the Optics temporal
filter checkbox is used. Invalid settings preserve the existing test. It does not pause, reset or otherwise mutate the main simulation.
The sidebar buttons still control the main run; use the controls on the test page.

**Initial state** offers Rightward, Leftward, or Two opposing. In Two opposing,
the primary fields define rightward pulse 1; a second group defines leftward pulse
2 with independent FWHM, Gaussian radius, energy, physical center and HG order.
Both use the same material switches and start in one shared carrier state. Each
seed is normalized to its own requested energy before complex fields are added;
no combined-field renormalization is applied. Same-branch envelope overlap near a
mirror can contribute coherent cross terms to the initial total and is reported.
Energy cards include all stored light. Selecting Two opposing defaults the plot
window to Full cavity window so both unfolded traveling branches are visible.
An explicitly selected narrower zoom stays around pulse 1's initial center.

The chart below the carrier map folds both traveling branches onto physical z
relative to the diode center and displays their summed power density (W/µm).
It has independent lateral-x and half-range controls, defaulting to x0 and±20mm,
with gain/absorber shading. Opposing pulses move in opposite physical directions.
Starting shapes are overlaid as dashed orange lines; current shapes are solid
teal, using the same physical scale. The temporal Initial versus current pulse
chart uses those same styles. The physical reference comes from the immutable
initial intensity map and stays fixed while the fields evolve.
This is an instantaneous, display-only view of unique material/substep and arm-ring
samples; temporal-chart shifts do not apply. Arms retain their facet-referred
lumped spatial maps. Coordinates respect material group velocity, air velocity
and the modeled mirror positions. Larger views preserve extrema with bounded
transport rather than changing the solver grid.

Pulse-energy and duration sweeps vary pulse 1 only, keeping pulse 2 fixed. Material
and optics sweeps affect their shared configuration. Sweep energy ratios use total
initial energy; final FWHM still describes the strongest final lobe at the selected
overlay x. Per-point `initial_pulses` metadata records both definitions.

1. Define intensity temporal FWHM (ps), Gaussian-envelope1/e² intensity radius
   (µm at a diode-facet reference), horizontal HG order0–3, energy (pJ), explicit
   shared Setup conversion W/(µm·a.u.), physical z of the pulse center from the left facet,
   and initial direction. Negative z lies in the left arm, z>chip length in the
   right arm. Available range follows mirror-derived or legacy arm delays.
2. Choose independent gain and absorber switches. All three switches unchecked
   gives a lossless-material test: stimulated field/carrier interaction is off,
   and passive mirror, output-coupler, internal/out-of-stripe and edge attenuation
   and temporal amplitude filtering are off. Diffraction, GDD and configured
   spatial maps remain. Enable passive losses separately when wanted. Switches
   and pulse parameters take effect only on Create/reset test pulse.
3. Create the pulse. Carriers start at the biased no-light steady state (pumped
   gain, unbleached absorber); no spontaneous noise is added. Advance an exact
   number of finest solver time steps, or one RT, repeatedly. Pause stops at a
   safe test batch boundary, which need not be an RT boundary.
4. Compare original/current curves at any represented x. Both share the same
   W/µm scale, with no independent normalization. Change the display shift or
   align peaks; neither changes the physical state. Zoomed windows wrap at the
   cavity seam; full view shows the unfolded cavity. Current carrier image
   includes all material cells and both sections at the resulting instant.

The pulse is normalized once to the requested energy using the explicit scale.
The displayed pJ value is a **numerical stored-field estimate**, not a calibrated
physical laser energy: local normalized material laws still do not enforce
carrier–photon conservation. The estimate sums unique field residence cells,
including substep delay histories and the compensated half-FIR delay, times dx
and dt. It excludes duplicate latest-plane samples, filtered look-ahead caches
and old FIR overlap. Finite dispersion-filter memory and spatial projection can
change this estimate even when explicit losses are off; it is not renormalized
to hide such changes. Use grid/window convergence and zero-GDD identity-arm tests
as references before interpreting a fully dispersive cavity.

In material, initial HG fields are freely diffracted from the relevant entry
facet. In arms, the requested HG entrance mode is propagated backward with the
adjoint of the sampled spatial map. This avoids amplifying poorly represented
components by inverting finite-window or sampling losses. The forward entrance
profile may differ from the request; relative errors above 1% are reported.
Arm lineouts use facet-referred coordinates, not the beam between
individual laboratory lenses. Initial z placement is approximate at material
section/substep resolution. TEM labels describe the injected horizontal order,
not enforced cavity eigenmodes. Initial state supports one pulse or two opposing pulses.

The original intensity map is an immutable float64 temporary disk map, removed
on replacement/server shutdown; tests are not currently portable checkpoints.
Native ABI12 supports the test switches. Rebuild, restart and hard-refresh after
updating to this feature. No new dependencies.

### Pulse parameter sweeps

The test bench includes a separate **Start sweep** section: current pulse definition
and Setup/Optics, parameter start/end/positive step, and exact time steps per point.
A fresh noise-free pulse and biased carrier equilibrium are created for every
value. Final stored-field energy (pJ) is plotted against the parameter as points
finish; the table also records energy ratio, final intensity FWHM (ps) and elapsed
ps. FWHM is measured at the selected pulse-overlay x from full-resolution samples
after the final step, using the nearest interpolated half-maximum crossings around
the strongest peak on the periodic cavity. It is independent of chart zoom/scale;
unavailable widths show a dash. Sweep JSON includes `final_fwhm_ps` (null if
unmeasurable). An optional summary-table checkbox adds per-pulse energy, ratio to
that pulse's initial energy, and FWHM for two-opposing results. Final traveling
directions match their corresponding initial directions, independent of left/right
positions. Energies partition
full-resolution laterally integrated power at the valleys between resolved lobes;
FWHM uses the selected lateral lineout. Missing/unresolved metrics show a dash.
These are stored for every paired sweep so the columns can be toggled after
completion; JSON exports `final_pulses` and `pulse_detection`. Initial pulse energy (pJ) is also sweepable: each point overrides the pulse energy
while current and other settings stay fixed. Energy ratio reports E_out/E_in for
gain/saturation comparisons. Intensity FWHM (ps) is also sweepable, varying initial
duration at fixed initial pulse energy. The range uses the ordinary pulse-duration
limits (at least 2 dt and at most one eighth of the cavity period). The original
overlay identifies its reference FWHM. Gain recovery and absorber recovery at 4.8 V (ps) are
also sweepable, including zero. Both solvers use max(value, 1e-9 ps) internally for
these recovery inputs, preserving entered values in configuration and results;
absorber voltage scaling is applied afterward. Enable the corresponding material
interaction for recovery scans. Gain current, absorber bias, GDD and output fraction
use the same parameter laws as the ordinary bench.
The relevant interaction/filter must be enabled, and the pulse must reach it.
Nominal collision position is unavailable with mirror-derived geometry.

Up to50 points and20million fine steps per point. A separate lazy worker keeps
one sweep pulse at a time. It preserves the main run and individual test pulse;
Stop keeps finished points, discards the unfinished point. Temporary results can
be exported as JSON, including captured configuration/pulse, dt, warnings and
per-point energy. No full fields/checkpoints are retained per point. Later metrics
can be added to the same per-point result records. See HOW_TO_RUN.md for workflow.

Completed pulse sweeps additionally retain a bounded final temporal lineout per
point and overlay all final profiles in distinct colors, with parameter-value
legend. Choose capture x before Start sweep. The shared “Plot window around the
original pulse” selector also controls sweep pulse and N charts, before or after
completion (20/50/100/250/500 ps or full window). Pulse profiles retain all six zoom
levels; older sweeps need rerunning to capture them. Profiles are centered
on their own final peak with a common unnormalized intensity scale (W/µm); they are
included in sweep JSON. No full per-point field state is retained, so past runs
cannot be resampled at a different x. Energy diagnostics still integrate the full
numerical state independently of the profile display window/reduction.

Sweeps also overlay gain-center and absorber-center N histories at the selected
profile x. Colors match final pulse shapes, N is fixed to0–1, and elapsed ps runs
from initialization without peak alignment. Zoom windows follow the strongest
departure from initial N in each chart; the full-window option shows all elapsed
time. The full advancement
is sampled at finest dt using existing Python/native probes, including initial N;
bounded streaming extrema reduction avoids retaining an entire long trace per
run. Curves and actual sampled coordinates are exported with each sweep point.


### Shared power-density scale and output units

Setup contains power_density_scale (default1 W/(µm·a.u.)), used by ordinary output
diagnostics and newly initialized single-pulse tests/sweeps. The test page no longer
has a separate scale input. At lateral pitch dx in µm, P_W=C*dx*sum_x|E|² and
E_pJ=dt_ps*sum_t P_W. The vertical mode is already integrated. The output signal
already includes extraction; no second output-coupler factor is applied.

Snapshots add units, a power object (train/pulse/compressed in W, history in pJ),
and metrics output_energy_pj, peak_power_w and average_output_power_w. Legacy raw
train, normalized pulse/compressed and *_au metrics remain available for compatible
consumers and normalized saved-run comparisons. Energy per window includes every
pulse, rather than one pulse inferred from the RF count. Local time-probe intensity
is displayed as W/µm. Spectra/RF/AC/lateral-profile relative normalization remains.

Configs/checkpoints persist the scale; missing values default1. Legacy pulse API
power_scale inputs are accepted and promoted into the effective test configuration;
new browser requests use Setup only. Main-run dynamics are unchanged by C; fixed-pJ
test initialization changes normalized amplitude with C. Calibration and consistent
carrier/photon energy exchange remain independent physical-model work.
