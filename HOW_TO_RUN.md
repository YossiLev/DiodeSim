# Run DiodeSim on macOS or Linux

## Start the server

Run these commands from the DiodeSim project directory. The server requires
Python 3.10 or later and NumPy. For a fresh checkout, set up a local environment
once on each machine.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

Start the server with the project's Python environment.

```bash
.venv/bin/python -m diodesim
```

Open [DiodeSim](http://127.0.0.1:8765) in a browser on the same machine. The server
binds to localhost. If port 8765 is busy or you want to choose a different
directory for saved runs, use the options below and open port 8766 in the browser.

```bash
.venv/bin/python -m diodesim --port 8766 --data-dir /path/to/saved-runs
```

Saved runs go to `.diodesim/runs/` relative to the launch directory by default.
To keep a run across a restart, pause it, wait for the round-trip boundary, and
save a checkpoint before pressing **Ctrl+C** in the server terminal. Completed
sweep jobs have their own checkpoints. Restarting discards the sweep queue.

## Build the optional C / FFTW CPU engine

DiodeSim automatically selects a compatible native build and falls back to
NumPy when one is unavailable. For compute-heavy runs, check the sidebar for
**C / FFTW CPU engine**.

### macOS

Install the Xcode Command Line Tools if needed. Use Homebrew and Python built
for the same CPU architecture.

```bash
xcode-select --install
brew install fftw libomp
```

### Linux

Install an OpenMP-capable C compiler and the double-precision FFTW3 runtime
(`libfftw3.so.3`). On Debian, the following command installs both.
[Debian compiler packages](https://packages.debian.org/stable/build-essential) ·
[Debian FFTW runtime](https://packages.debian.org/stable/libfftw3-double3)

```bash
sudo apt install build-essential libfftw3-double3
```

### Build and launch

On either platform, build with the same Python environment you use to launch
the server. Rebuild after changing NumPy, editing the native engine, or moving
to another machine. Restart the server after rebuilding.

```bash
.venv/bin/python -m diodesim.build_native
DIODESIM_BACKEND=c .venv/bin/python -m diodesim
```

`DIODESIM_BACKEND=c` requires the native engine and reports an error when it is
unavailable. Use `DIODESIM_BACKEND=python` to select NumPy explicitly.
`DIODESIM_THREADS` sets the native thread count from 1 to 32. By default it uses
up to six threads, limited by the CPU count, and small grids run serially.

## Keep the server awake during long runs

DiodeSim computes in a separate worker process. A background browser tab can
delay progress and tab-icon updates. Calculation continues while the server
machine is awake, even if its display turns off. A system suspend stops
simulation progress until the machine wakes.
[Apple sleep settings](https://support.apple.com/en-ie/guide/mac-help/mchle41a6ccd/mac) ·
[Linux sleep states](https://docs.kernel.org/admin-guide/pm/sleep-states.html)

### macOS

Keep the MacBook lid open and use this command in place of the normal launch
command. `caffeinate -i` prevents idle system sleep until the server exits.
See `man caffeinate` for details.

```bash
caffeinate -i .venv/bin/python -m diodesim
```

### Linux

On a systemd-based Linux machine, use this command to inhibit idle and sleep
actions while the server is running.
[systemd-inhibit documentation](https://www.freedesktop.org/software/systemd/man/latest/systemd-inhibit.html)

```bash
systemd-inhibit --what=idle:sleep --why="DiodeSim running" \
  .venv/bin/python -m diodesim
```

## Check a slow run

- Check the engine in the sidebar and compare seconds per round trip using the
  same grid and settings. Switching operating systems alone gives no predictable
  speedup.
- Check the numerical grid. With the default stepping scheme, doubling
  longitudinal cells roughly quadruples the work per round trip.
- Look for competing CPU use, including simultaneous sweeps, and for memory
  pressure or swapping. Sustained CPU load can also make the machine hot enough
  to reduce available CPU performance. On macOS, Activity Monitor shows CPU use
  and memory pressure. [CPU activity](https://support.apple.com/guide/activity-monitor/view-cpu-activity-actmntr43452/mac) ·
  [Memory usage](https://support.apple.com/en-au/guide/activity-monitor/-actmntr1004/mac) ·
  [CPU temperature management](https://support.apple.com/en-us/102172)


## Use the optical geometry in a simulation

In **Optics test bed**, adjust either arm. Every valid edit automatically updates
Experiment setup; there is no staging button. Review Setup and click **Start new
run** to use the geometry. Existing runs retain their geometry on Continue.
Single-pulse Create/reset and both sweep workflows use the current linked setup.

Mirror distances set arm delays; frequency is a derived reading. Full slow-axis
ABCD maps propagate returning fields, and one-way maps produce mirror profiles
on their own lateral scales. The left temporal grating/filter has a synchronized
enable switch in Setup and Optics. **Full spatial optics** uses the maps;
**delay-only** remains the bypass speed test. Fast-axis optics stay in the test bed.
Wavelength, group index, total chip length and stripe width are shared between
editors; changing chip length in Optics preserves the Setup gain/absorber ratio.
Invalid optical geometry must be corrected before starting or downloading a setup.

**Download configuration + optics** in Experiment setup saves **diodesim-setup.json**:
a versioned object with `config` (simulation settings) and `optics` (the complete
optics editor, including both axes, divergence, pulse-spacing and view settings).
Use **Load configuration** in the same place to restore both. Legacy flat config
JSON and partial JSON are accepted: supplied fields replace corresponding values,
unspecified fields remain unchanged. Nested objects merge; supplied arrays replace
whole arrays. For example, `{"gain_current_a": 6}` changes only current. A partial
combined file such as `{"optics":{"left":{"mirrorMm":400}}}` changes one mirror.
Supplied full optics determine overlapping geometry/shared optical quantities.

Separate **Load optics** and **Download optics** still work during this transition.
Loading an old optics file immediately updates the linked Setup. Browser storage
still remembers the optics working copy; use the combined download to transfer
the full setup to another computer. Checkpoints preserve numerical state and solver
geometry; combined setup files also preserve the full optical drawing controls.
Refresh the browser after updating; this change requires no C rebuild.


## Record pulse motion inside the diode

1. Open **Inside the diode** and press **Record on next roundtrip**, above Forward
   intensity. It also works while a run is in progress.
2. Wait for the selected complete round trip to finish and the requested clips to
   be extracted. The live simulation pauses automatically.
3. Choose one of the three moments, then **Play beam intensity** or scrub the time
   slider. **Previous/Next frame** moves by exactly one solver Δt. Both beams and
   carrier population advance together in the existing diode charts.
4. Choose **Return to snapshots** for normal views, or **Continue** to resume the
   preserved numerical state.

Clips span ±50 ps, truncated at round-trip boundaries. Only requested recordings
are produced. Temporary disk use is shown before requesting (8 GB maximum); fine
Nx/Nz/dt can need gigabytes and an extra solver replay. Movies are not checkpoints
and disappear on replacement, new-run/load/import or server shutdown. The optical maps also animate one chip length of air on each side, matching the
snapshot view. Exterior slice positions work during playback; gray marks unavailable
fields and existing lens/reconstruction limits still apply.

The updated native engine uses ABI 12. Rebuild with
`.venv/bin/python -m diodesim.build_native`, restart the server, and hard-refresh
(Ctrl+Shift+R) to load the controls.


## Display phase fronts

In **Inside the diode**, choose **Intensity only**, **Phase only**, or **Both**
above the beam maps. Both provides four optical images: intensity and phase for
each direction. It works for captured snapshots, Current state, and new animations,
including the surrounding air on both sides.

Use the cyclic 0–2π color key to read the slowly varying envelope phase. Low light
fades to white; adjust **Full phase color above … %** to control the fade. Gray
indicates unavailable fields. This is envelope phase; the optical carrier itself
is not resolved. The phase reference stays fixed during playback.

Old saved intensity captures do not contain phase. Choose Current state or advance
a complete round trip to collect it. Existing temporary movies are replaced when
the server restarts. Native ABI 12 is required: rebuild with
`.venv/bin/python -m diodesim.build_native`, restart and Ctrl+Shift+R.

### Local diode time traces in Output diagnostics

The new card has three time charts, default x = 0, +80 and −80 µm. Solid teal
shows |E₊|²+|E₋|² at the diode's z center; dashed blue/orange show N at the
centers of the gain/absorber. Intensity uses the left axis; N uses a fixed 0–1
right axis. The actual nearest sampled cell positions are reported.

To change positions: pause, edit the three x inputs, click **Apply probe
positions**, and Continue for one RT. Only these diagnostic records are cleared.
Checkpoints preserve positions and their full-resolution time records; old
checkpoints collect fresh data. New runs use default positions. The plots show
a full most-recent RT, independent of the three frozen snapshot moments.

Rebuild the native engine for ABI 12 with `.venv/bin/python -m diodesim.build_native`,
then restart the server and hard-refresh the browser. No new dependencies.

### Fourier-screen overlay at the end mirrors

In Output diagnostics → Normalized lateral intensity, select either end mirror.
Solid teal shows that mirror's normalized intensity; dashed orange shows the
normalized external screen intensity for 10 cm propagation, an ideal f=10 cm
lens, and 10 cm more propagation. The common x axis uses actual positions in µm
at the two planes; it does not rescale one curve to match the other's width.
Other observation channels retain a single profile. Both curves use the same RT
averaging window. Old checkpoints need a complete newly calculated RT before
this extra profile is available. No actual mirror transmission is added to the
cavity. Native ABI 12 requires rebuilding, restarting the server and refreshing.


### Adjusting a paused run

Six marked Experiment setup fields apply on **Continue**: gain current, reverse
bias, output fraction, grating GDD, gain recovery and absorber recovery. Edit them
while paused; the notice lists pending changes. Continue applies those six fields
and advances the existing state. All other setup edits require Start new run.
Save a checkpoint after changes to preserve the active values and change history.

A GDD change updates the current left-arm filter without changing arm delays. If
an enlarged filter needs older beam history that was not retained, a message
reports the zero-filled prefix and resulting transient. GDD remains bypassed if
the current run bypasses temporal filtering. Restart the Python server and refresh
the browser for this feature; the native ABI remains11, with no new C rebuild.

### Pulse verification workflow

Open **07 Pulses test bench**. Set the shared power-density scale in Experiment setup, then fill the pulse
definition, choose initial z/direction and interaction switches, and Create/reset.
The **Initial state** choices are Rightward, Leftward and Two opposing. Two opposing
uses the main parameters for rightward pulse 1 and reveals separate duration,
width, energy, position and mode controls for leftward pulse 2. Both pulses share
the interaction switches. Energy readouts total both pulses. Choosing Two opposing
selects Full cavity window so both directional branches are visible on Create/reset.
You can then choose a narrower window; that zoom remains around pulse 1.

Below **Current carrier population N**, **Total power density versus physical z**
shows both traveling directions added at each physical position. Zero is the diode
center, with gain/absorber shading and facet/transition markers. Its own **Lateral
x (µm)** input selects a lineout, and **Half-range about diode center (mm)** defaults
to20 (−20 to+20mm). Changing either display control never advances the test.
Opposing pulses move in opposite directions on this physical axis. The vertical
unit is W/µm at the selected lateral sample, rather than power integrated across
x. The starting shapes are dashed orange and the current shapes solid teal, on
one shared physical scale, matching the Initial versus current pulse chart.
Starting shapes remain fixed as the pulses advance and can be resampled with the
spatial x/range controls. Time-chart shifts/window controls do not affect this chart. Outside the diode,
the existing arm fields remain facet-referred lumped-optics profiles, not a new
propagation calculation between lenses. The view ends at the modeled end mirrors.
Each Create/reset reads the current Experiment setup and Optics editors directly;
you do not need Start new run first. It rebuilds the separate
test worker state with the current grid/material settings and lens/mirror geometry.
Optics also supplies wavelength, group index, chip length (Setup section ratio
preserved), stripe width and its temporal-filter checkbox. Setup controls the arm
bypass mode. The main simulation remains unchanged. All losses and material
switches initially off provides a clean propagation baseline.

Advance steps (one step=the displayed solver Δt) or advance one RT. Repeat without
reinitializing. Inspect original/current pulse at different x values; use peak
alignment or manual shift and a zoom window to compare shapes on the same scale.
The energy cards show a conversion-based numerical estimate; the carrier image
shows the current instantaneous N throughout gain and absorber. The main sidebar
buttons and main run are separate. Test definitions/switches need Create/reset.

The main material model remains uncalibrated and not energy conservative between
carriers and photons. The pJ conversion does not change that. Finite filter/window
errors are deliberately visible rather than normalized away. Test pulse records
are temporary, with one initial intensity disk map (8*Nt*Nx bytes).

Rebuild with `.venv/bin/python -m diodesim.build_native` (ABI12), restart the Python
server, then hard-refresh the browser. Ordinary main-run switches default to the
original full gain/absorber/passive behavior.

### Pulse parameter sweeps

In **07 Pulses test bench**, fill the pulse definition and switches, then
use **4 · Pulses parameter sweep**. Choose the parameter, start/end/positive
step, and number of finest solver time steps per pulse. Press **Start sweep**;
Create/reset and Start new run are not prerequisites. The current Setup and
Optics editors are captured at sweep start, then held fixed except for the swept
parameter. Each point starts with a fresh pulse of the specified energy and fresh
biased no-light carriers, with noise disabled. Points do not continue one another.
The selected initial state is used at every point, including both opposing pulses.
Energy and Intensity-FWHM ranges override pulse 1 only; pulse 2 retains its entered
settings. Other swept material/optical parameters apply to the shared simulation.
Energy / initial uses total initial stored energy. Final FWHM reports the strongest
final peak at Pulse overlay x rather than tracking either pulse's identity.

Initial pulse energy (pJ), Intensity FWHM (ps), bias, gain current, gain recovery (ps), absorber recovery
at 4.8 V (ps), GDD and output fraction are available. Recovery values may start at
zero: calculations use max(value, 1e-9 ps), while the entered value stays in saved
settings and sweep results. Absorber bias scaling applies after this reference-time
floor. Enable gain for gain-recovery scans and absorber for absorber-recovery scans.
For an initial-energy sweep, the range overrides the pulse energy field at each
point; current and other configuration values stay fixed. Use the Energy / initial
column for the energy gain factor E_out/E_in; enable gain interaction to study gain
saturation versus input energy. The chart shows final energy versus initial energy. Nominal collision
coordinate is derived from Optics geometry and cannot be swept as an independent
number. Enable the relevant interaction switch; an inactive parameter can produce
a flat curve. GDD requires full arms/temporal filtering, and output fraction needs
passive losses enabled. Advance far enough to reach the affected arm or section.

For an **Intensity FWHM (ps)** sweep, the range overrides the initial pulse duration
at each point while keeping initial pulse energy fixed. Durations must span at
least two solver time steps and at most one eighth of the cavity period, as for
an individual test pulse. The dashed original shows the first successful point's
input pulse, with its FWHM identified in the legend.

The final stored-field energy chart and table update after each finished point.
The table includes energy ratio, **Final FWHM (ps)** and actual elapsed ps (dt times
exact step count). Final FWHM measures the strongest final pulse at **Pulse overlay x**
after the last requested step. It uses full-resolution intensity samples with
linear interpolation of the nearest half-maximum crossings, including across the
cavity seam. Changing the plot window, alignment or normalization does not change
the measurement. A dash means no bounded pulse is measurable or an older result
lacks the metric. For several separated peaks, this reports the strongest lobe.

For two-opposing sweeps, check **Show separate final metrics for pulse 1 and pulse
2** above the summary table. It adds each pulse's final energy (pJ), energy / its
own initial energy, and FWHM (ps), alongside the existing totals. Pulse labels keep
their initial traveling directions: final rightward ↔ initial rightward, final
leftward ↔ initial leftward, regardless of spatial order. You may toggle the columns
after completion
without rerunning; all new two-pulse results retain these measurements in JSON.

Detection uses full-resolution total power integrated across lateral x. Resolved
half-maximum lobes are divided at the intervening power minima, and energy is
integrated across each full basin without subtracting background. FWHM uses the
selected Pulse overlay x inside that basin. No pulse, an unavailable lateral FWHM,
or an ambiguous multi-pulse result shows a dash for the unavailable data. A single
surviving pulse fills its direction's slot and leaves the other blank. More than
two resolved pulses, or two in the same direction, cannot be assigned uniquely.
These labels match traveling directions rather than tracking pulse history through
mirror reflections. Older sweeps need rerunning to populate the new measurements.

This first version uses time steps rather than a distance, since propagation
speed differs in semiconductor and air. At most50 points, positive sweep step,
1–20,000,000 time steps per point. End is included when reached by the increment.

**Stop sweep** keeps completed results and discards the unfinished point. Export
JSON to retain the complete plan, pulse definition, warnings and result records.
Results are otherwise temporary and replaced by the next sweep. The sweep uses
its own worker and leaves both the main run and individual test pulse unchanged.
Only one sweep pulse is held at a time; temporary initial-reference disk storage
is released between points. Energy remains a conversion-based numerical estimate,
with the same calibration and finite-window/dispersion limitations as the bench.

Restart the Python server and hard-refresh the browser for this feature. No C
rebuild is needed.

The sweep also shows **Final pulse shapes · all completed runs** below the energy
chart. Each completed run has a different color and a legend entry with its swept
parameter value. Peaks are aligned at0ps; curves share the same W/µm intensity
scale and are not individually normalized. For input-energy scans, amplitude
changes therefore remain visible.

Set **Pulse overlay x (µm)** before starting the sweep (default 0 µm). The
closest represented x is reported and cannot be changed for completed runs.
The shared **Plot window around the original pulse** selector controls the
individual comparison and sweep pulse/carrier charts. Change it before or after
a sweep: 20, 50, 100, 250, 500 ps, or full window. Final pulse windows follow each pulse's
peak, including across the cavity boundary, and retain the existing alignment
and vertical-scale options. The energy-versus-parameter chart is unchanged.
Compact preset lineouts, absolute peak travel times and sampled x are exported
in JSON. Long windows use extrema-preserving display reduction; evolution and
energy calculations are unchanged. Rerun older sweeps to capture all zoom levels.

Beside that selector, **Shift whole picture (ps)** moves the individual comparison's
original pulse, current pulse and diode markers together within the selected window.
Positive values move right; negative values move left, wrapping at the cavity seam.
The **Display shift of current curve (ps)** remains an additional independent offset.
Align and Reset display shift change only that current-curve offset. Create/reset
preserves the whole-picture shift and selected window. These display controls do not
advance the simulation; the whole-picture shift does not change sweep plots.

Two more sweep overlays show **Absorber population N** and **Gain population N**
versus elapsed simulation time. They sample the central represented material cell
of each section at **Pulse overlay x**, using the same run colors as the pulse
profiles. The caption reports actual sampled x and z coordinates. Both use fixed
N limits0–1 and retain their initial values. They are time histories, not final
population snapshots or averages. Unlike the pulse-shape overlay, time is measured
from initialization without peak alignment. Each zoom window centers on the largest
departure from initial N across the runs in that chart and stays within the
recorded range. Flat histories center on the elapsed interval. The full-window
option shows the complete advancement, including recovery after passage.

Every fine step is sampled using the existing carrier probes; long histories are
reduced with minima/maxima preserved in bounded time bins. Compact carrier curves
are included in sweep JSON, with sample count and dt. Rerun sweeps after updating
to acquire these histories. Choose Two opposing in Initial state to initialize
two counterpropagating pulses sharing these carrier populations.


### Power and energy units

**Experiment setup → Provisional material law → Power-density scale** is the
shared conversion factor C in W/(µm·a.u.), default1. There is no separate editable
test-bench scale. Start new run applies it to a main simulation; Create/reset and
Start sweep read it directly from Setup for new tests. Continue preserves the
active main run's scale. Config exports and checkpoints retain it; old files
without the field default to1.

The model's vertical mode is already integrated: local power density is C|E|²
in W/µm, output power is C Δx sum_x|E|² in W, and energy in pJ is
Δt_ps sum_t P_W. Do not multiply by the vertical height or output-coupler fraction
again. The displayed output is already the extracted beam. Overview output train,
strongest pulse and external-compression curves use watts; energy history, output
energy card and main sweep energy use pJ. Local diagnostic probe beams use W/µm.
Relative spectra, RF spectra, autocorrelation and normalized lateral profiles keep
their original normalized/relative units. Carrier N and phase are unchanged.

**Output energy / round trip** is the sum of all output pulses in the latest
cavity window, not energy per individual pulse. Two300pJ pulses contribute600pJ.
Unit conversion uses full stored samples; display downsampling is not used to
integrate energy. External compression shows both curves on one power scale.

C changes readout units without changing ordinary field/carrier propagation.
For a newly created test with specified physical pJ, C also sets the normalized
initial field amplitude needed for that energy. Keep C fixed while tuning the
normalized saturation scales. These are conversion-based units: the choice C=1
and a tuned saturation scale do not establish experimental calibration or repair
carrier–photon energy conservation. No C/native rebuild is required for this feature;
restart Python server and hard-refresh browser.


## Idle browser communication

The browser checks progress once per second only while a calculation is active.
Main simulation and main parameter sweeps are checked independently. The single-
pulse test bench stops periodic requests when both its test and sweep are idle,
paused or finished, even when that tab is visible. Button actions and display
changes still fetch their required data; opening the test tab refreshes it once.
Starting/advancing/resuming work automatically resumes progress updates, and the
final results are fetched before polling stops. Refreshing the page checks current
server state. Changes made from another window are not automatically detected
while this window is idle. No C rebuild is required; refresh the browser.
