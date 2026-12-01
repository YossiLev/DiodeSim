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
optimized version-3 solver, with a roundoff/replay warning. Other incompatible
solver checkpoint versions are rejected.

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

During a run, the worker sends lightweight previews about every two seconds.
Heavy temporal diagnostics (spectra, autocorrelation, external compression) refresh
when paused and are then cached. The Diagnostics view identifies the round trip
of its cached analysis. Running maps are downsampled for display only; paused maps,
checkpoints and the numerical grid keep full resolution.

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
1 ps pulse calculation. At nz=1,200, Δt is about 0.049 ps, but this Python time loop
is substantially slower. The app reports resolution and estimates main-state memory;
temporary arrays and JSON snapshots require additional memory. It rejects excessive
allocations and unresolved contact regions, but passing validation does not establish
physical or numerical convergence.

No coherent carrier grating, explicit material polarization, carrier transport,
calibrated semiconductor gain/absorption spectrum, thermal response, or general
ABCD/spatial–spectral grating propagation is implemented yet. Consequently this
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
  worker.py       Process lifecycle, commands, sweep execution, state events
  server.py       Local HTTP API and asset serving
  web/            HTML/CSS/JavaScript client; canvas charts, no framework build
tests/            Numerical, persistence, API/process and optional browser checks
Design/           Original static UI concepts
PROJECT_NOTES.md  Experimental context, decisions, and project handoff
```

`TravelingWaveSolver.advance(steps)` is the intended acceleration boundary. It keeps
contiguous NumPy arrays in the numerical worker. Profile it before moving the loop
into C/C++ or another compiled backend; avoid per-cell Python-to-C calls and repeated
large-array copies. A future backend must preserve the state/checkpoint contract
or declare a new solver version. The web server need not change with that backend.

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
