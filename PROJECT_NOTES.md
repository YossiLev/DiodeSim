# DiodeSim — project and physics handoff

Last updated: 2026-12-31 (Asia/Jerusalem).

## Purpose and current stage

Model a broad-area InGaAs semiconductor laser in a linear external cavity, with an electrically defined gain section and saturable absorber. Study spontaneous pulse formation, spatial mode selection, chirp, and the dependence of counterpropagating pulse interactions on collision position.

The eventual application is a Python simulation server with an HTML client for visualization and parameter control. C routines and CUDA are possible acceleration options, not decided requirements.

The user explicitly requested these stages:

1. Discuss the physics, optical layout, device, parameters, and relevant phenomena.
2. Discuss software architecture, components/classes, and graphical design; skeleton code may then be appropriate.
3. Collect the numerical parameter requirements and verify which can be measured or estimated.
4. Produce a complete UI design for inspection and revision.
5. Build the simulation.

**Current status: the user explicitly authorized implementation after reviewing the UI and choosing a Python server with an HTML/JavaScript client. A first working application and provisional numerical backend now exist.** Historical stage-1 and static-only statements below describe earlier decisions; the implementation entry at the end is the current handoff. Physical parameter calibration and final equations remain open.

## Experimental system: user-confirmed facts

### Semiconductor chip

- Custom InGaAs diode, intended wavelength approximately 1064 nm. The user describes it as a bulk diode with continuous P and N layers and a uniform semiconductor structure along its length. Do not silently substitute a quantum-well or quantum-dot device model.
- Total chip propagation length: 5 mm.
- Forward-biased gain length: **4.5 mm**. An earlier approximate mention of 4 mm is superseded.
- Reverse-biased absorber length: **0.5 mm**, immediately adjacent to the gain and spanning the broad stripe.
- Approximate optical cross section: **300 micrometers horizontally by 1 micrometer vertically**. The active carrier-generation layer thickness and effective optical mode height need not be identical; their precise definitions remain unresolved.
- Facets are AR coated. Residual reflectivities are not yet known.
- Gain current is approximately 5 A.
- Absorber reverse-bias magnitude is adjustable, approximately 3–6 V.
- Rectangular electrical contacts define the approximately 300 micrometer injection width. Multiple bond wires distribute current to/from the contacts.
- A small gap in the metallization separates the gain and absorber contacts so they can receive opposite biases.
- **No etching or longitudinal structural discontinuity separates gain and absorber.** The different behavior comes from the electrical connections. No other isolation structure was reported.
- The user believes layers above and below the active area confine light. Whether these are ordinary index-guiding cladding layers or another structure is unverified; do not assume literal mirror layers.
- The earlier mention of silicon was not established as a material specification. Continue to record the device as InGaAs pending actual device documentation.

### Orientation and cavity topology

The current unambiguous orientation is:

Left mirror / grating arm -> optics -> **gain -> absorber** -> optics -> **PBS output-coupling arm / right mirror**.

On returning from the right arm, the beam encounters absorber first, then gain.

- Linear resonator, although the grating path folds spatially.
- Both end mirrors are nearly 100% reflective.
- Short-focus spherical lenses near the chip have focal length approximately 8 mm.
- Cylindrical lenses control the slow horizontal axis; spherical lenses act on both axes. Exact positions and the complete current prescription remain to be collected.
- Left arm includes two transmission gratings and a telescope that permits an effective grating separation of either sign. “Negative distance” means effective optical separation, not a negative physical free-space length.
- Right output arm includes a PBS and quarter-wave plate with an end mirror.
- The first PBS passage transmits the diode-selected polarization with essentially no intended extraction. The complete double passage through the PBS/plate/mirror arrangement extracts about **90% of power**, leaving about 10% to return toward the chip, before other losses.
- This 90% is the loss of a complete output-arm visit, not 90% independently on both PBS crossings. A reduced field boundary would therefore have magnitude factor sqrt(0.1), plus the return phase and other optical effects.
- Placement of loss relative to the gain and absorber matters; do not smear the large output loss uniformly around the cavity.
- Fundamental cavity repetition frequency: **215 MHz**, as stated in the thesis. Corresponding round-trip time: approximately 4.65 ns.
- With two equally spaced circulating pulses, output repetition is **430 MHz**. Earlier estimates of 5 ns / 200 MHz / 400 MHz were approximate and are superseded.
- A 215 MHz round trip corresponds to approximately 1.394 m vacuum-equivalent group optical path. Physical arm lengths must account for the semiconductor and other elements; they are not established by this number alone.

### Spatial behavior

- Vertical direction is the fast-diverging axis; horizontal direction is the slow-diverging axis.
- There is **no deliberate slit or hard spatial filter in the current setup**. Soft filtering comes from cavity propagation and return overlap with the finite diode region.
- The optical mode does not necessarily fill the 300 micrometer stripe.
- Intensity and phase vary across the stripe and along the chip. Beam width and shape can evolve within both gain and absorber.
- A camera measures the spatial profile at one end mirror. Operation is usually Gaussian-like / mostly TEM00; higher transverse modes are also observed, particularly at lower absorber reverse bias.
- “Single mode” here means predominantly a single transverse spatial mode. Mode-locked pulses require multiple longitudinal frequencies with an organized phase relationship.
- A Gaussian-looking image at one plane does not justify imposing a fixed Gaussian field throughout the chip.
- The user corrected a typo: they **do think** both gain and absorber must be segmented/resolved in z and lateral x.
- The diode selects the operating polarization. A scalar optical field is a possible initial approximation; polarization rotation in the output arm must still be represented by its appropriate optical action.

### Temporal and spectral behavior

- The measured output pulses before external compression are typically around 10 ps, and may be longer when additional intracavity chirp is introduced. Exact duration depends on operating point and measurement interpretation.
- The goal is **not 1 ps pulses everywhere inside the cavity**. The output has bandwidth and spectral phase permitting external compression to approximately 1 ps or shorter.
- A separate external grating pair compresses the extracted pulses; pulse duration is assessed with an autocorrelator.
- Adding negative intracavity dispersion to attempt compression experimentally narrowed the spectrum instead of improving the compressed duration.
- The current strategy is to support highly chirped/stretched intracavity pulses and compress externally. Increasing stretching to improve bandwidth is a research direction, not a guaranteed modeled outcome.
- Approximate gain lifetime quoted by the user: 2 ns. Absorber recovery versus voltage is not yet specified.
- Pulses emerge from noise; they are not experimentally seeded.
- Two circulating pulses are common, but one, more than two, CW, or unstable operation are acceptable simulation outcomes if physically produced.
- Changing relative arm optical lengths changes where the pulses collide: gain, absorber, or outside the chip.
- Collisions in the absorber produce particularly interesting coupled/stable behavior.
- The relative optical phase of the pulses is unknown and must not be prescribed as locked without evidence.

### Available measurements

The user reports measuring practically all previously requested observables and more:

- Optical spectra, including intracavity spectra.
- RF spectra and time-domain pulse trains.
- Spatial profile at one mirror.
- Autocorrelations / externally compressed pulse measurements.
- Gain and absorber characterization was broadly included in the user's statement that the suggested measurements exist, but specific datasets and extracted quantities have not yet been inspected.

Do not assume absorber recovery times, diffusion constants, material polarization times, or calibrated gain/index curves have already been provided.

## Physical modeling direction discussed (provisional, not implementation)

### Field and carrier variables

The recommended starting direction is **bidirectional complex slowly varying envelopes**, E_plus(x,z,t) and E_minus(x,z,t), coupled to spatially resolved carrier dynamics. The user has explicitly emphasized lateral and longitudinal nonuniformity.

- Resolve horizontal x across the stripe and longitudinal z through the chip, with time dependence.
- Gain and absorber both require local carrier populations, not one population per entire section.
- Treat the chip as a continuous optical waveguide with spatially varying electrical drive. Do not insert an artificial refractive boundary or Fresnel reflection at the contact gap.
- Account for local gain depletion, absorber bleaching, carrier-induced index, diffraction, and transport as justified by physical data.
- Uniform electrical drive under each contact is a possible first approximation; it does **not** imply uniform carriers or optical intensity. Multiple wires do not prove uniform current density.
- Consider an electrically driven transition near the contact gap and carrier diffusion across the gain–absorber boundary. The appropriate transport model and boundary conditions remain unresolved.
- The finite stripe edges are not automatically perfect mirrors or perfectly opaque walls. Lateral guiding, current spreading, and outside-stripe losses require characterization or explicit assumptions.
- Vertical structure could initially be reduced to a guided-mode profile and effective overlap factors. This is a proposed approximation requiring verification, not a confirmed full description.

### Why intensity alone is insufficient

Intensity plus carrier rate equations can capture energy balance, saturation, recovery, pulse competition, and shared saturation during a collision. They do not retain the optical phase needed for chirp/compression, coherent collision coupling, or general diffraction/interference.

Both intensity and complex-field models need carrier populations. Adding phase does not replace carrier/occupation equations.

Complex envelopes do not require direct resolution of each optical cycle. The approximately 1064 nm carrier oscillation is factored out; the envelopes retain relative phase and spectral phase.

### Complex fields versus Maxwell–Bloch

- Retaining optical phase does **not** automatically require full Maxwell–Bloch or semiconductor Bloch equations.
- A reduced traveling-wave model can couple complex fields to carrier populations through a complex, frequency-dependent material response.
- Maxwell–Bloch-type models additionally evolve material polarization (optical dipole response), distinct from the beam polarization direction.
- Whether material polarization can be approximated/eliminated depends on its relaxation time, optical bandwidth, and relevant dynamics. It is not decided solely by a 10 ps pulse duration.
- Finite gain/absorption bandwidth and associated phase response must be represented. A single lifetime and constant linewidth-enhancement factor may be inadequate; this remains to be checked.
- No final equation set or numerical method has been selected.

### Two separate collision mechanisms

1. **Shared carrier saturation:** both waves deplete gain or bleach absorption in the same material, potentially coupling energy and timing without fixed optical phase.
2. **Coherent interference and material grating:** interference writes carrier/absorption/index modulation that couples the counterpropagating fields.

The total interference pattern contains the term 2 Re[E_plus E_minus* exp(2 i k0 z)]. Responding only to |E_plus|^2 + |E_minus|^2 omits this mechanism even if the optical fields are complex.

- Here k0 denotes the chosen in-medium reference propagation constant; equivalently the fringe period is approximately lambda_vacuum / (2 n_eff).
- Equal coherent copolarized waves have antinode intensity four times either individual traveling wave's intensity, with fringe-averaged intensity twice the individual intensity.
- A possible reduced carrier representation is N = N0 + N2 exp(2 i k0 z) + complex conjugate. N2 is a dynamic complex grating amplitude, allowing grating strength and position to evolve without resolving every optical fringe with the longitudinal grid.
- Such a grating needs formation, relaxation, diffusion, and consistent coupling back to the fields. Retaining only the first spatial harmonic is an approximation to assess, not a settled choice.
- Diffusion can strongly suppress fine gratings; their existence/strength must not be assumed merely from field overlap.
- Shared saturation and coherent grating coupling should be distinguishable in the physical model so their roles can be tested.

### Nonlinearity, collisions, and noise

- “Effective Kerr” in this discussion primarily means carrier-induced refractive-index changes, with memory. Distinguish this from instantaneous electronic Kerr response and slower thermal lensing.
- Local carrier-induced index gives temporal phase modulation and spatial lensing. A fixed lens or fixed Gaussian would obscure the intended dynamics.
- Pulse overlap occupies a finite region, not a mathematical collision point. Illustratively, assuming group index 3.5, a 10 ps pulse occupies about 0.86 mm in the chip, and the characteristic overlap extent associated with a fixed inter-pulse delay is of order 0.43 mm. This is comparable to the absorber length. The exact overlap profile depends on pulse shapes and duration conventions; 3.5 is an illustrative assumption, not a measured device parameter.
- A 2 ns gain lifetime and 4.65 ns round trip do not by themselves enforce exactly two pulses.
- Spontaneous-emission noise must initiate the fields; the pulse count, phase relationships, stability, spectra, and transverse profile should emerge.
- Matching spectra and a clean RF train support synchronization but do not alone prove a fixed relative optical phase.
- The carrier-grating / gain-managed dissipative-soliton interpretation is a hypothesis to test, not behavior to hard-code.

## Research document and evidence

User-supplied PDF: `Msc_Thesis_PhD_proposal__Eden_updated (1).pdf`.

Original path on this computer: `/home/yossi/Downloads/Msc_Thesis_PhD_proposal__Eden_updated (1).pdf`.

The PDF was read using extracted text, particularly sections 2.5–2.7, 3, and 4. It has **not been copied into this project**, so it will need transferring separately for access on another computer. The temporary extracted text at `/tmp/diodesim-thesis.txt` is not a portable project artifact.

Important document observations:

- Approximately 215 MHz fundamental, 430 MHz two-pulse output.
- External compression reported around 786 fs, versus a calculated transform-limited duration around 536 fs; these belong to a specific measured operating point, not every setup configuration.
- End-mirror scans distinguish gain collisions (narrower spectrum, irregular energy modulation), absorber collisions (stable train and broader common spectra), and collisions beyond the chip (alternating energies and split spectra).
- Example absorber-collision spectra are around 6–8 nm wide at -20 dB; outside-chip examples reach roughly 15 nm with double peaks. Bandwidth conventions and operating points must be preserved when comparing results.
- Negative intracavity GDD narrowed the measured optical bandwidth when overall cavity length was held constant.
- Lower absorber reverse bias permits higher spatial modes; increasing bias favors the fundamental spatial mode.
- Output-coupler position relative to gain and absorber affects output power. The user's current orientation above is authoritative for the baseline.
- The document includes older/different layouts and hard-slit filtering experiments. Do not import those as current configuration requirements.
- The document discusses coherent coupling and gain-managed dissipative solitons as physical interpretations; existing measurements do not settle every mechanism.

Relevant modeling references consulted:

- Hybrid modeling of semiconductor active sections and external dispersion/nonlinearity: https://www.nature.com/articles/s41598-021-89508-6
- Bidirectional field / carrier / polarization traveling-wave formulation: https://www.wias-berlin.de/people/radziuna/PAPERS/nusod02summary.pdf
- Semiconductor model hierarchy and time/frequency descriptions: https://doi.org/10.1063/5.0302486
- Traveling-wave study including diffusion of carrier gratings: https://experts.arizona.edu/en/publications/traveling-wave-model-of-a-multimode-fabry-p%C3%A9rot-laser-in-free-run/
- Colliding pulses with microscopic carrier dynamics in a different semiconductor geometry (related physics, not the same device): https://journals.aps.org/prapplied/abstract/10.1103/PhysRevApplied.18.024006

## Open physical questions / next discussion

The formal numeric inventory is stage 3; these are currently unresolved physics inputs:

- Vertical layer structure, guided-mode profile, confinement factors, and whether a fixed vertical mode is adequate.
- Lateral guiding and outside-stripe optical behavior.
- Gain and absorption spectra and carrier-dependent refractive response at relevant currents/voltages.
- Gain saturation, recombination/recovery, and any needed fast carrier processes.
- Absorber recovery versus reverse bias: one timescale or fast and slow components; saturation and unsaturable losses.
- Material dephasing/polarization response versus bandwidth: reduced susceptibility versus explicit polarization dynamics.
- Carrier diffusion/transport and current spreading, especially near contact edges and the gain–absorber boundary.
- Actual electrical transition profile and possible leakage between oppositely biased contacts.
- Residual facet reflectivity, distributed losses, calibrated output coupling, grating efficiencies, mirror/lens apertures.
- Exact lens prescription, distances, telescope magnification, grating geometry/orientation, dispersion including higher orders if necessary, and arm group delays.
- Mapping mirror motion to collision position inside the dispersive chip; account for group index and finite overlap rather than assuming a direct geometrical mapping.
- Which existing raw datasets and device specifications will constrain these quantities.

## Immediate continuation

Review this physical summary with the user, continue stage 1 as needed, and agree on the physical approximation level before software design. The leading candidate is bidirectional complex envelopes with local x–z carrier dynamics and explicit treatment of any collision grating, while validating the vertical-mode and material-polarization reductions. Do not seed a predetermined two-pulse/Gaussian solution as a substitute for spontaneous formation and mode selection.

## Continuation — 2026-12-01: representation discussion and UI review

This entry supersedes the earlier instruction to remain exclusively in stage 1: the user has now explicitly requested UI design mockups. A final physical equation set and software architecture are still undecided; building the numerical simulation has not been requested yet.

Representation discussed:

- A field history at each reference plane is E(x,t); external arms need not be meshed along every free-space longitudinal point.
- The user proposes one near-identity round-trip ABCD map per arm. For arbitrary fields this defines a paraxial diffraction operator rather than a fixed Gaussian q parameter. Horizontal and vertical maps may differ; delay, phase, loss, and dispersion remain separate.
- The user proposes FFT processing of time blocks for dispersion. Blocks require overlap/guards and sufficient temporal support to avoid artificial wraparound; feedback must remain causal.
- A convenient possible grid has diode dz approximately vg*dt, advancing one cell per step. This is not a mandatory numerical method.
- With illustrative ng = 3.5 and dt = 0.05 ps: diode dz approximately 4.3 micrometers; approximately 1,050 gain cells plus 117 absorber cells. Exact alignment is a later numerical choice.
- At 215 MHz, approximately 93,023 time samples span a full 4.65 ns round trip. This includes two diode passages: approximately 2,333 travel samples in the chip and approximately 90,690 in the external arms. There is one physical diode grid holding both fields.
- With 256 lateral samples the illustrative diode grid has approximately 299,000 spatial locations. Beam history storage is manageable, but updating every diode cell every temporal step for many round trips may dominate cost. Benchmark before promising interactive run speed.
- Material populations are shared by both optical directions, not independent carrier reservoirs. More detailed states may include separate electron/hole or energy/momentum populations. If explicit material polarization is retained it can have directional components P_plus and P_minus. Carrier-grating phase means spatial phase of a population pattern, not an optical phase attached to individual carriers.

UI request and delivered concept:

- User requested a `Design` folder with one or more sample HTML files, **no JavaScript**, showing proposed controls and data displays for review.
- `Design/index.html`: cavity schematic, pulse count and duration, full-round-trip pulse train, pulse detail, startup evolution, playback concept, gain/bias/collision/GDD/extraction controls.
- `Design/diode.html`: separate forward/backward x–z intensity maps, shared carrier-density map, carrier-grating magnitude map, lateral slice, time/slice/quantity controls.
- `Design/diagnostics.html`: optical and RF spectra, external compression, autocorrelation, mirror-plane lateral profile, observation-plane selection and measurement-overlay/import concepts.
- `Design/setup.html`: geometry, arm delay and ABCD concepts, material parameter provenance, physics choices, numerical grid and noise/storage controls.
- Shared `Design/styles.css`; local SVG figures embedded in HTML; no fonts, libraries, or other remote assets required. Open index.html directly in a browser. Transfer the entire Design directory.
- All plotted data are explicitly illustrative and controls disabled. Links and native HTML details expanders work. No numerical simulation, measurement import, or working run/export functionality is implemented.
- Sample GDD, ABCD entries, delay values, carrier maps and profiles are design placeholders, not calibrated physical inputs or predictions. Controls and plots are proposals to revise with the user.
- Desktop overview and diode views were visually inspected with headless Chrome; static checks verified no scripts/event handlers and valid local file links. Responsive styles are provided.

Next step: user inspects the HTML views and requests revisions to the controls, layout, and displayed quantities. Preserve the physics discussions while avoiding premature solver implementation.

### UI review revision 02

The user reviewed the initial mockups positively and requested the following additions. All have been reflected in the static HTML design; the simulation itself remains unimplemented.

1. **Reversible diode orientation:** configuration chooses gain→absorber or absorber→gain from left to right. Arms and output coupler stay fixed. z=0 remains the left facet; absorber coordinates become either 4.5–5.0 mm or 0–0.5 mm. Mockups show both orientations in setup, while the selected example maps remain absorber-on-right. Changes apply before a new run.
2. **Additional lateral observation channels:** both end mirrors; entering and exiting fields separately at each diode facet (four directional channels); output near field and far field. Diagnostics shows a selected-plane plot plus an expandable eight-channel comparison. Far field uses angle in mrad. Direction labels refer to physical propagation, independent of electrical orientation.
3. **Optional lateral M²:** calculation checkbox and per-profile result placeholders. Proposed calculation uses second moments of the complex field, not a Gaussian fit to intensity. Temporal weighting can be pulse-integrated, instantaneous, or averaged over round trips. No calculated M² values are claimed in this static design.
4. **Incremental advancement:** numeric round-trip increment for each Start/Continue, with automatic pause after that increment. Example: paused at RT 1,600, increment 100, next pause RT 1,700. Manual Pause/Continue remains. The user can change the increment between continuations.
5. **Reproducible randomness:** master seed is part of configuration; Regenerate seed selects a new independent run without modifying a paused run's PRNG states. Independent source streams (initialization, ongoing noise, etc.) derive from the master seed with their mapping saved.

To satisfy the user's wish to resume later, mockups also distinguish Save/Load configuration from Save/Load checkpoint. Configuration plus seed reproduces startup under the same numerical conditions; continuation needs fields, material state, arm/dispersion buffers, integration state, time, and current state of every random stream. Solver version/settings must accompany the saved data; cross-backend bitwise reproducibility is not promised.

Validation: no JavaScript or event handlers, links and fragment targets checked, all eight spatial channels present, revised overview and spatial diagnostics visually inspected in Chrome. All run/seed/orientation/M² controls remain disabled as appropriate for the requested static mockup.

An optional question was sent asking whether later designs should include parameter sweeps (e.g. collision position / absorber bias), side-by-side saved-run comparisons, both, or neither. These additional features were not implemented pending user preference.

### UI review revision 03 — user requested both study features

The user answered **both parameter sweeps and side-by-side run comparison**. Added `Design/experiments.html` and a fifth navigation entry on every page. All remain static HTML/CSS with no JavaScript.

- Sweep controls: physical parameter, inclusive range/step, optional second axis, realizations per point, fixed-total-delay versus fixed-opposite-arm collision scans, startup from noise/same checkpoint/ordered continuation, and shared versus independently derived seed sets.
- Shared seed sets depend on master seed and replicate identifier, omitting parameter-point identifier; independent sets also include point identifier. Preserve these mappings with the study.
- Per-job round-trip budget, initial interval to discard, analysis window, and final checkpoint option. A finite job is not automatically assumed converged. Ordered scans are explicitly distinguished because of possible path dependence.
- Example plan: collision z from 4.2 through 5.3 mm in 0.1 mm steps, 12 points × 3 realizations = 36 jobs; maximum 2,000 RT each. Queue contains no completed results. Summary controls support distributions across realizations and optional 2D maps.
- Saved-run comparison: two selectors, configuration/provenance differences, analysis interval, physical observation channel, pulse choice, time alignment, and normalization. Same-axis side-by-side example spectra, pulse envelopes, and lateral profiles. Optional overlay display and export layout controls are shown.
- Comparison examples are synthetic and clearly labeled; actual derived metrics are blank because no runs are loaded. No real sweep, checkpoint, import, or comparison engine has been built.
- Validated five-page navigation, local links/fragment anchors, disabled mock controls, absence of JavaScript, and Chrome rendering of the new page. README updated for all five pages.

Continue design review with the user; simulation implementation and final numerical formulation remain separate future work.

## Implementation started — 2026-12-01

The user accepted the recommendation of a **Python application server, separate numerical workers, and compiled C/C++ or GPU acceleration only where profiling justifies it**, then explicitly said to start building. Implementation is now authorized; do not treat the earlier stage boundary as a continuing prohibition.

### Running the application

- From the repository root: `python3 -m diodesim`, then open `http://127.0.0.1:8765`.
- Requires Python 3.10+ and NumPy. Both are available on this machine. `pyproject.toml` supports installation and the `diodesim` console entry point; test dependency is pytest.
- No frontend build, Node dependency, CDN, or external font. The working client is `diodesim/web/`, separate from the untouched static concept files in `Design/`.
- Local-only standard-library HTTP/JSON server for this first version. It launches numerical work in a spawned process, keeping HTTP responsive. A sweep uses its own worker, separate from the active single run.
- Saved state lives in `.diodesim/runs/` by default, ignored by Git. Use `--data-dir` and `--port` to change storage and port.
- Read `README.md` for operation, structure and checks, and `MODEL.md` for the actual equations and limitations.

### Working software features

- Start from noise; Pause at next round-trip boundary; Continue for a requested positive increment with automatic pause. New-run draft configuration is separate from an existing run's state.
- Editable device geometry, gain current, absorber bias, orientation, grid, carrier assumptions, arm B/C transforms, dispersion and output extraction. Configuration validation reports derived timestep, grid and approximate memory and rejects excessive allocations.
- Master seed, regeneration for a new run, and three independent streams for initialization/forward/backward noise. Sweeps derive their per-replicate seeds explicitly.
- Configuration JSON import/export. Complete checkpoint save/load and portable NPZ download/import. Checkpoints use no pickle and include arrays, carrier state, arm delays and temporal-filter histories/indices, diagnostic accumulators, current step, all RNG states, solver version, Python/NumPy versions and precision. Same-environment replay is tested; cross-backend/version bitwise identity is not promised, and differing checkpoint environments are reported.
- Actual output history, strongest-feature FWHM, energy evolution, optical/RF spectra, autocorrelation, external-GDD postprocessing, x–z forward/backward maps, normalized shared excited fraction, and lateral slices.
- All eight observation channels and optional lateral M² using complex-field second-moment accumulators over the corresponding cavity window. No independent Gaussian beam constraint. Mirror-plane channels are explicitly labeled effective midpoint proxies; output is referred to the right diode plane pending the actual optical prescription.
- One-dimensional parameter sweeps with noise restart per point, same/independent seed sets, replicates, per-job round-trip limit, pause/resume/stop, final checkpoints, live result table/plot and JSON export.
- Saved-run comparisons with configuration differences, same-axis side-by-side spectra and peak-centered envelopes, and JSON export.

### Provisional numerical backend — not validated experimental physics

- Solver identifier `traveling-wave-normalized-2`. NumPy complex128 fields E_plus(z,x), E_minus(z,x); one shared normalized excited fraction N(z,x). Vertical direction is reduced out.
- One-cell propagation per timestep, local analytic frozen-field carrier recovery/saturation, carrier-dependent complex gain, transverse Fourier diffraction, finite injected stripe and padded absorbing boundaries, independent additive noise, two external circular delay buffers, output coupling on right-arm return.
- A causal FIR models left-arm Gaussian spectral filtering and GDD. Its length scales with dispersion/sampling rather than assuming independent short periodic FFT blocks. The FIR center delay is subtracted from the arm's pure delay; total round-trip delay remains correct.
- Restricted arm maps are B propagation then C phase (ray matrix [[1,B],[C,1+BC]]), not full arbitrary ABCD. Full calibrated optical prescription remains to be implemented.
- **There is no coherent carrier grating, explicit material polarization, carrier diffusion/current spreading, residual facet feedback, calibrated spectral susceptibility, or thermal response yet.** Shared saturation is present; coherent collision physics is not. No fake grating map is supplied.
- Field power/energy and saturation scales are normalized, not watts/joules. N is an excited fraction, not density in m^-3. Pump law and voltage dependence are explicitly uncalibrated, exposed in setup and documented in MODEL.md. They must be replaced/validated against the experimental device.
- Default 40 z × 32 x grid gives dt ≈ 1.459 ps and 3,187 samples/round trip. This is a fast workflow grid, **not sufficient for a converged 1 ps calculation**. nz=1,200 gives dt ≈ 0.049 ps, at considerably higher CPU cost. General scientific conclusions require resolution studies.
- No imposed pulse number, relative phase locking, Gaussian lateral mode or prerecorded output curve. The local-maxima count is a threshold diagnostic, not a declaration of mode locking.
- RF is currently one cavity window, so resolution is approximately the fundamental frequency; no narrow linewidth claims. Sweep metrics are final-window diagnostics without assumed stationary averaging.

### Validation and next work

- Numerical tests cover grid/delay budget, material orientation, zero-noise zero-field behavior, shared depletion/bleaching, bounded populations, Gaussian second-moment M², peak-preserving display decimation, seeds and exact checkpoint replay including populated delay histories.
- API/process integration tests exercise actual local HTTP server, incremental stop, manual pause boundary, invalid inputs, checkpoint continuation and a small multi-point sweep.
- Optional `tests/browser_smoke.py` uses Chrome CDP plus websocket-client to exercise real client buttons, checkpoint import, M², all views, comparison and a sweep; it is separate from the normal dependency-light pytest suite.
- Main backend integration boundary for acceleration: `TravelingWaveSolver.advance(steps)`. Move substantial batched work into compiled kernels after profiling, without per-cell foreign-function calls or unnecessary array copies. No custom C or CUDA is implemented yet.
- Remaining design features include two-axis sweeps, ordered continuation scans, measurement import, full snapshot playback, longer-record RF analysis and calibrated physical camera planes. These are not claimed as working in the live client.
- Most important next scientific tasks: agree on calibrated material variables/laws and units, add and validate coherent grating coupling and transport, resolve bandwidth/index response, implement the actual optical transfer, establish convergence and benchmark fine-resolution kernels before acceleration.

Implementation verification: **24 pytest tests passed**, JavaScript syntax and client asset/ID checks passed, and the real-browser smoke workflow passed with no JavaScript exceptions. The latter included two distinct saved runs in comparison, portable checkpoint import, M² and a completed sweep. Test artifacts were kept in temporary directories; the application was then started on port 8765 with the default project data directory and an empty, paused RT-0 state. Start it again with `python3 -m diodesim` if that development process is no longer running.

### Orientation control discoverability

The user could not find the orientation selector under Experiment setup → Device & cavity. Added a synchronized **Absorber side · next new run** selector directly above the overview cavity diagram. It edits the same draft as Setup. A pending-change hint explains that Start new run applies the orientation and resets state; Continue and the diagram preserve/show the existing run. Both left/grating-arm and right/output-arm options are available. JavaScript syntax and placement/options were checked. No user-run server process was restarted or modified by this UI edit; reload the browser to load the updated assets.

## Performance revision — fine-grid diagnostics and dispersion

The user ran nz=1,200 (approximately 95,615 samples per round trip at 215 MHz)
and found it extremely slow. Profiling identified billions of local cell updates
per round trip, repeated full temporal FFT diagnostics, and direct long-FIR
dispersion convolution. The user explicitly requested removal of heavy running
diagnostics and optimization of dispersion; **no compiled diode update or GPU
backend was added in this revision**.

Implemented:

- Solver version is now `traveling-wave-normalized-3`.
- Live snapshots run no temporal FFT/compression/autocorrelation. Output power is
  maintained incrementally. Updates are spaced two seconds after snapshot creation,
  with additional lightweight control-command responses.
- Full analysis runs when paused, with a cache keyed by integration step and
  external compressor GDD. Live frames retain the previous analysis with its own
  original step/GDD metadata; the Diagnostics view explicitly labels it deferred.
  Analysis/export controls requiring full results are disabled during a run.
- Live spatial transport is capped at 160 z × 128 x display samples. Physical fields,
  timestep and numerical grid are unchanged; paused snapshots and checkpoints retain
  full resolution. The diode view explicitly distinguishes previews from full maps.
- Arm FIR evaluation uses overlap-save FFT blocks of up to 1,024 samples. Blocks
  only look ahead into the already-known pure-delay buffer; block size is limited
  by that buffer, preserving causality with no added propagation delay. Temporal
  filtering and the fixed transverse linear transform are batched together.
- New checkpoint schema 2 stores partially consumed filter-output caches and cache
  indices, plus incremental output power. Same-version checkpoint replay is bitwise
  exact in tested environment, including crossings of FFT block boundaries.
- Existing solver-version-2/schema-1 checkpoints are imported using their original
  fields/carriers/delay histories and an explicit warning about changed floating-point
  summation order. The model parameters, FIR coefficients and physical delays are
  not changed by this optimization. Other incompatible solver versions remain rejected.
- README and MODEL document operation, analysis timestamps, FFT causality and migration.

Validation: **31 numerical/API tests passed** (27 numerical/persistence/performance-path
tests plus 4 API tests), JavaScript syntax/compilation checks passed, and the real-browser
workflow passed on an isolated port-8767 server. New regressions compare optimized arms
against the original direct-FIR oracle for 1/9/129/3,103 taps, nonlinear feedback,
wrapped history/delay buffers and multiple block boundaries; assert that lightweight
and cached analysis paths call no temporal FFTs; test legacy import and exact new
checkpoint continuation; and verify deferred running/full paused API frames.

Short timings on this machine with system Python/NumPy, nz=1,200 and nx=32:

- 256 stepping samples: 1.93 s before, 1.48 s after (~23% less time).
- One live snapshot: 0.566 s before, 0.0033 s after; a new full analysis still costs
  about 0.55 s, and a cached full snapshot about 0.007 s.
- 512 stepping samples under the old/new running update policies: 6.83 s before
  (7 full updates), 2.76 s after (1 lightweight update), approximately 2.5× speedup.

These are short benchmarks, not completed-round-trip or steady-state run timings.
Fine-grid diode updates remain the main next acceleration target. NVIDIA device
access was checked separately: a GTX 1080 with 8 GiB is present outside the sandbox,
but no GPU speedup is claimed or implemented.

The user's server/process and saved runs were not stopped or changed. To use the
new code, save a checkpoint if needed, restart the server, and reload the browser.
No extra packages or reinstall are required for an editable installation. Isolated
test artifacts remain in temporary directories; no test runs were added to project
storage. The browser smoke helper now accepts --port and --cdp-port so future checks
can avoid interfering with the user's server and browser.


## Native round-trip engine revision (2026-12-01)

User requested moving a full calculation of one or more round trips into C,
with an `n_roundtrips` parameter starting at 1. Implemented:

- `TravelingWaveSolver.advance_roundtrips(n_roundtrips=1, progress=None)`; validated
  integer increments 1–10,000. `advance(steps)` remains available.
- Optional C/FFTW engine in `diodesim/native/engine.c`, built locally by
  `python -m diodesim.build_native` using the active Python/NumPy environment.
  The ignored `engine.so` is already built for `.venv` (NumPy 2.5.5).
- C owns the time loop, fused carrier/material/field update, bidirectional shifts,
  batched FFTW diffraction, noise sampling, arm ring operations, output history,
  profiles and spatial moment accumulation. Python owns all persistent arrays.
- NumPy's static random-sampler library is linked, using the same PCG64 states and
  real-then-imaginary order as Python; no new RNG/checkpoint format. Generator
  locks are held while C executes. Arm overlap-save `_refill()` remains a Python/
  NumPy callback every arm block, preserving the established causal filter.
- OpenMP defaults to four threads for large grids. `DIODESIM_THREADS=1..32` controls
  this; small grids run serially. No CUDA/GPU implementation was added.
- Backend auto-selection when a matching build exists. `DIODESIM_BACKEND=c` requires
  C and gives explicit errors; `python` forces the reference. A NumPy change needs
  rebuilding; a missing/mismatched build automatically falls back in auto mode.
- Live worker now makes one C call per complete round trip, with synchronized
  progress/control callbacks every 64 steps. It acknowledges pause during the
  native call and stops at the next RT boundary. Sweeps still call in 64-step
  chunks for their existing pause/stop logic. Heavy diagnostics remain deferred.
- UI footer/sidebar identify the actual C/FFTW or NumPy engine. Checkpoint metadata
  includes the backend/FFTW version. Cross-backend load warns about floating-point
  replay differences. Same-backend continuation is bitwise in the tested environment.
- `scripts/benchmark_engine.py` measures complete increments with no server or saved
  run files; defaults to one RT, with grid/backend/thread/RT count arguments.

Measured with the user's `.venv` Python 3.12.3 / NumPy 2.5.5, FFTW 3.3.10, 4 threads:

- Full RT at nz=40, nx=32: Python 1.491 s, C 0.445 s (~3.35×).
- Matching 512-step fine-grid test at nz=1200, nx=32: Python 2.666 s, C 0.801 s (~3.33×).
- **Completed fine-grid RT**: 95,615 steps, **150.627 s**. This is an actual C run,
  not an estimate. No complete Python fine-grid RT was timed in this revision.
- Full temporal snapshot diagnostics are excluded from these engine timings.

Native tests compare complete reference/native trajectories (including odd lateral
FFT sizes and reversed orientation), threaded-grid steps, random state, batched vs
split RTs, and exact checkpoint continuation across partial arm blocks. Existing
API tests verify advance/save/load/sweep/pause with the native engine enabled.
The physical model remains unchanged and uncalibrated; coherent carrier-grating
coupling and other previously documented missing physics remain unimplemented.

Restart the server using the active virtual environment to use C. Do not stop the
user's server automatically. Rebuild on another computer; compiler/OpenMP and
`libfftw3.so.3` are required on Linux. README/MODEL include operation details.

Verification completed: **42 tests passed** (38 native/numerical/persistence tests
and 4 API/process tests). The 27 existing numerical tests also passed with the
Python reference explicitly selected. JavaScript syntax, Python compilation,
C compiler warnings, and `git diff --check` passed. API tests used temporary local
servers and data directories; the user's running server and saved data were not
modified. The optional browser smoke workflow was not rerun for this revision.


## Delay-only arm performance experiment (2026-12-02)

User remains dissatisfied with speed and needs Δt ≤ 0.1 ps for thousands of RTs.
Requested a test with dispersion and linear arm ABCD operators disabled, retaining
only delay and output-coupler loss outside the diode. Implemented a reversible,
configuration-backed test rather than deleting the full operator:

- New validated `arm_mode`: `full` (default/backward compatible) or `delay_only`.
- Setup → external arms has a mode selector. Start new run applies it; Continue
  preserves the old state/mode. Active bypass is prominently labeled in overview.
- Delay-only bypasses left-arm GDD AND Gaussian bandwidth filtering, both B/C maps,
  and the assumed 0.5% mirror loss. Only configured right-arm output extraction
  remains. Complex fields are copied exactly through full-length delay rings.
- Python DelayArm and C arm_step both have direct buffer paths, no arm FFTs or
  filter refill callbacks. No FIR center delay is subtracted; filter_taps=1.
- Diode diffraction, local carrier/gain/phase updates, noise, spatial output/far-
  field and second-moment diagnostics remain active. Mirror diagnostic proxies
  become copies of the outgoing facet fields; these are not calibrated camera planes.
- Native ABI and backend bumped to 2. Rebuilt engine.so using .venv. Existing
  native processes need restart; no user server or saved run was stopped/modified.
- Configuration/checkpoint mode persists, no schema change. Old configurations
  load with full optics. Full-arm parameters remain saved but are ignored in bypass.
- benchmark_engine.py accepts --arm-mode full|delay_only and optional --steps for
  short tests. Partial-test seconds/RT is explicitly marked estimated.

Measured complete one-RT runs, .venv NumPy 2.5.5, C/FFTW, 4 threads, nx=32,
nz=600: dt=0.09728952776612769 ps, 47,807 steps, full arms **38.6883 s**, delay-only
**37.5981 s**, approximately **2.8% less elapsed time**. Each is one measurement,
not a robust performance distribution; small timing differences are noisy.
1,000 RT at the measured bypass rate extrapolates to **10.44 h** excluding analysis;
1,000 RT were NOT run. Test artifacts are /tmp/diodesim-{full,delay}-arms-600.json.

Conclusion: external arm transforms are a small share of current stepping cost.
At nz=600, nx=32, one RT updates 917,894,400 material cells (both field directions
share a cell). The present dt=ng*dz/c scheme doubles both z and time sample counts
when dt halves, giving approximately quadratic temporal-resolution cost. Major
future work: profile and redesign diode stepping, consider decoupling time and
longitudinal resolution with a validated propagator/integrator, and benchmark
resident GPU processing. Do not promise a GPU speedup or silently alter physics.
No such algorithm/GPU changes were made in this experiment.

Tests added for exact complex delay transport with FFT/refill calls forbidden,
correct loss/extraction, ring wraps, bypass checkpoint replay, ignored arm
parameters, and native/reference agreement. Existing numerical regression tests
continue to cover the full operator. README/MODEL document operation and limits.

Verification: **47 tests passed** (43 numerical/native/persistence tests and 4
API/process tests), plus JavaScript syntax, Python compilation and diff checks.
API tests required sockets outside the sandbox and used temporary servers/data.
The native library is already rebuilt for .venv; no test files were added to
user run storage. Suggested next discussion: choose a practical RT/time budget,
then profile diode stages and assess a validated alternative to the dt↔dz
one-cell scheme and/or a GPU-resident backend. Do not claim this arm experiment
solves the thousands-of-RT performance requirement.

## Native engine annotations (2026-12-02)

Added explanatory comments throughout `diodesim/native/engine.c` at the user's
request. They describe the eight integration stages, flattened array layouts,
units and coefficient meanings, delay rings/filter caches, Python callback events,
RNG ordering/locks, local carrier equations, bidirectional shifts, complex gain,
diode diffraction/FFT normalization, noise/edge damping, observation channels,
spatial moments and round-trip bookkeeping. Comments distinguish diagnostic mirror
proxies and the delay-only experiment from diode propagation, and identify missing
physics. The phase-law comment explicitly records that alpha currently multiplies
the full net gain/loss coefficient, including fixed losses.

Verified that stripping comments/whitespace leaves identical source text; compiler
syntax/warning checks and `git diff --check` passed. No executable calculations,
ABI, parameters, backend binary or running server were changed. No rebuild or
numerical rerun is needed for this comments-only edit. Outstanding scientific and
performance issues remain those recorded above; next work is still profiling and
improving diode stepping / assessing GPU execution and calibrated physics.


## Numeric-only progress within round trips (2026-12-02)

User requested isolating data-transfer overhead: UI updates during a round trip
should update only numerical RT/time, with graphical data sent at completed RTs
and finally after the requested increment. Implemented across both boundaries:

- Worker `publish()` now sends scalar `progress` events without calling snapshot()
  while running inside an RT, including control-command acknowledgements. Existing
  approximately two-second heartbeat retained. No graphical arrays are copied or
  serialized on the worker queue for these messages.
- At EVERY completed RT, worker publishes a graphical snapshot. Final requested
  stop/manual-pause boundary publishes a final full-analysis snapshot. Running
  boundaries keep previous sampled-map/deferred-temporal-analysis behavior.
- WorkerSession merges scalar progress into cached state without recreating the
  cached graph. Graphical snapshots receive UUID revision tokens, including reset,
  load and analysis changes at an unchanged step. Failure/status information persists.
- `/api/state?since_snapshot=<revision>` omits snapshot entirely if unchanged.
  Plain `/api/state` remains compatible for unconditional inspection, returning the
  cached graph plus separate current `progress` values. Revision tokens distinguish
  sessions and state replacements. A fresh client retrieves one cached frame.
- Client stores the last graphical frame locally, polls conditionally and runs only
  renderProgress() for scalar responses; no canvas redraw or configuration rebuild.
  RT/time, target, progress indicator and control availability stay live. Graphical
  render() runs only on a new frame during automatic single-run polling. Cached
  data remains available for user-requested view changes. Labels describe cadence.
- Each RT generates a frame, but fast RTs may be coalesced by 1-second browser polling.
  Sweeps retain their existing separate job-progress endpoint/behavior.
- Numerical equations/C engine/checkpoint format unchanged; no C rebuild needed.
  Restart the Python server and reload the browser to apply. User process/data untouched.

Tests added: deterministic Python/native-worker scheduling with snapshot forbidden
inside a round trip; scalar payloads <400 bytes; every RT/final frame; API revision
omission, final completion and reset invalidation; JS polling simulation checks
that scalar updates preserve the cached graph, update RT/time and skip redraw,
while final data redraws. README/MODEL updated for this protocol. Outstanding
performance work remains measuring the actual speed impact and improving diode
stepping/GPU feasibility; no speedup is claimed from this revision alone.

Validation: 7 targeted worker/API tests passed (2 worker scheduling + 5 API/process),
client polling/render checks passed via `node tests/client_progress.js`, JavaScript
syntax/Python compilation and diff checks passed. API tests used temporary servers
and required local-socket permission outside the sandbox. No numerical tests were
rerun because solver calculations did not change. Full Chrome smoke was not rerun;
the client transport/render branch was exercised with mocked HTTP responses.

## CPU runtime pipeline optimization (2026-12-02)

User requested further runtime optimization after the scalar-only progress change.
Profiled the C time loop, then optimized independent work without changing physics,
cell/time resolution, random samples or diagnostic outputs:

- Old four-thread nz=600/nx=32/2048-step delay-only profile: Gaussian generation/
  packing 0.851 s (~52%), local carriers/field update 0.453 s (~28%), diode
  diffraction 0.237 s (~15%), noise/edge pass 0.076 s (~5%), diagnostics ~0.007 s.
  Graph/transfer work is excluded from these engine timings.
- New engine overlaps two independent PCG64 noise streams with the material and
  diffraction work. For >=3 actual team threads, threads 0/1 own the plus/minus
  RNGs, remaining threads update disjoint diode z-planes and execute row-wise
  two-direction FFTW plans. No FFT plan construction occurs inside parallel work.
- Barrier before postprocessing ensures all neighboring old fields have been read
  and both noise arrays are complete before any plus/minus field is overwritten.
  Each plane updates the same shared carrier equation and lateral Fourier operator.
  Small grids stay serial; one/two-thread teams use phased work sharing.
- Noise buffers keep real/imaginary blocks separate, eliminating complex packing
  passes. Same NumPy sampler, PCG64 states, variate counts and real-before-imaginary
  order are retained exactly. No counter-based RNG or approximated noise introduced.
- Scratch allocation reduced from 6*n to 4*n complex values plus diagnostic space;
  per-cell material factor is a local scalar, not a persistent scratch array.
- Compiler adds -fno-math-errno (solver never reads errno), without fast-math or
  finite-only assumptions; explicit overflow detection retained and tested.
- Default team increased from 4 to min(6, os.cpu_count()). DIODESIM_THREADS still
  accepts 1..32. Four and six are preferable to three on this six-core machine
  because three leaves only one material/FFT worker. benchmark CLI defaults match.
- ABI/backend bumped to 3 / c-fftw-cpu-3; library rebuilt for .venv NumPy 2.5.5.
  No checkpoint schema change. Existing checkpoint environment differences warn;
  new backend checkpoint replay stays bitwise in the tested environment.
- engine.c explanatory comments updated for the overlapped execution and barriers.
  README/MODEL updated. Existing scalar-only progress / RT-boundary plots preserved.

Benchmark evidence (same machine/Python/NumPy, snapshots excluded):

- Paired completed RT at nz=600, nx=32, dt=0.0972895 ps, 47,807 steps:
  archived old engine 4 threads **37.5165 s**, new engine 6 threads **21.1051 s**
  (44% less time, 1.78x throughput); final normalized output energies identical
  to reported double precision (0.011669590028340615).
- New full-optics completed RT, same grid: **21.3224 s**, output energy
  0.010045186462408163. No arm simplification required for the pipeline speedup.
- Three-trial medians, 1,024 steps after 64 warmup steps, delay-only:
  nz=600 old4=0.8612 s, new4=0.5436 s, new6=0.4479 s;
  nz=1200 old4=1.5343 s, new4=1.1216 s, new6=0.8901 s.
- Temporary raw results: /tmp/diodesim-runtime-comparison.json,
  /tmp/diodesim-runtime-baseline-full-rt.json,
  /tmp/diodesim-optimized-full-rt-600.json,
  /tmp/diodesim-optimized-optics-rt-600.json.
- Full long-run speed is not established by short trials; 1,000 RT were not run.
  At 21.1 s/RT, 1,000 RT extrapolates to ~5.9 h before analysis, still substantial.

Validation: **59 tests passed** including numerical/Python reference agreement,
full/delay-only arms, checkpoint replay, scalar progress/API behavior and sweeps.
New tests verify bitwise equal fields/carriers/output/moments and RNG states across
1/2/3/4/6 threads for even/odd lateral grids, plus retained non-finite detection.
C warning/syntax, Python compile, JavaScript syntax, client polling assertions and
`git diff --check` passed. API tests used temporary local servers with socket
permission outside the sandbox. User's server and saved runs were not changed.

To apply: restart using .venv and check c-fftw-cpu-3 in UI. Explicit command:
`DIODESIM_BACKEND=c DIODESIM_THREADS=6 .venv/bin/python -m diodesim`.
C binary is already rebuilt locally; rebuild on another computer. Further large
speedups still require investigating GPU-resident stepping or a validated change
to the dt/dz-coupled integration method. No GPU/physical-model changes made here.

Fine-grid completion measurement: nz=1200, nx=32, dt=0.048644763883063845 ps,
95,615 steps, delay-only arms, new engine/six threads: **89.5430 s per completed
RT**, final normalized output energy 0.01169221176144253. This is an actual full
RT, not an extrapolation; raw result is /tmp/diodesim-optimized-full-rt-1200.json.
Its roughly 4x cost relative to nz=600 remains consistent with the dt/dz coupling.

## Independent time sampling / delayed sections and checkpoint I/O (2026-12-02)

User asked to reduce algorithmic O() cost and improve loading/computation, with web
research if useful. Implemented an OPTIONAL numerical discretization change; the
old spatial/time-coupled reference remains the default. Do not describe the fast
mode as identical fine-spatial-grid physics or silently apply it to an existing run.

Research consulted (primary sources):
- https://www.nature.com/articles/s41598-018-38183-1 (published characteristic/
  delay-algebraic section method separates temporal and spatial resolution).
- https://numpy.org/doc/stable/reference/generated/numpy.savez_compressed.html
- https://numpy.org/doc/stable/reference/generated/numpy.lib.npyio.NpzFile.html
  (compressed NPZ vs stored arrays, lazy loading). Some full-article fetches were
  blocked by site access checks; search excerpts supplied the method description.
  Our lumped complex-gain/Fourier split does NOT implement that paper's quantum-dot
  material model or its exact trapezoidal polarization scheme.

Implementation:

- Config `temporal_substeps` K is integer 1..64 (default 1). Material count M=nz is
  independent of fine temporal samples: dt=ng*L/(c*M*K). Typical test M=120,K=5
  gives dt=0.09729 ps; M=120,K=10 gives dt=0.04864 ps with the default device.
- Complex plus/minus arrays remain [M,nx], latest plane fields. Extra persistent
  plus_history/minus_history arrays [K,M,nx] retain outgoing plane fields sampled
  at every dt. At step q, slot q%K supplies the upstream field K samples earlier.
  Histories are empty for K=1. Carrier equations update each dt using latest p/m;
  gain/phase/diffraction are lumped over dz at section planes. Both Python and C
  implement the same recurrence. This is a coarser spatial numerical approximation.
- Each external arm includes K-1 additional storage samples for the chip's facet
  half-section transits. Delay is exactly 2*(M-1)*K+(Dl+K)+(Dr+K)=2*M*K+Dl+Dr.
  FIR center-delay subtraction still applies. No temporal interpolation is used.
- Noise amplitude per section is sqrt(K*dt)*sqrt(N)*stripe*noise_amplitude, retaining
  unsaturated accumulated per-transit variance as section count decreases at fixed
  fine sampling. Different material grids still give different stochastic
  realizations; no continuum-normalized spontaneous-emission claim is made.
  Numerical edge damping is raised to K to retain per-transit edge attenuation.
- Main diode stepping cost O(Nt*M*nx*log(nx)): reference K=1 forces M proportional
  to Nt when dt is refined, yielding ~O(Nt^2) at fixed lateral size. Fixed M with
  growing K gives ~linear Nt stepping work instead. Temporal arm filters/final
  diagnostic FFTs retain their own complexity; no claim that all end-to-end work
  becomes exactly linear. Memory retains fine histories/delays and grows with Nt.
- Parallel threshold tuned from 4096 to 1024 material points to use the existing
  pipeline on smaller material grids. Default up-to-six threads retained.
- Native ABI/backend now 4 / c-fftw-cpu-4; rebuilt engine.so for .venv. Solver
  identifier traveling-wave-normalized-4, checkpoint schema 3 adds two histories
  (19 entries). v3/schema2 (17 entries) and v2/schema1 (14 entries) import as K=1.
  Existing tests' legacy archive fixture excludes the two new history arrays.
- UI adds "Time samples per section transit" and relabels z as material sections.
  Active fast mode is prominently labeled EXPERIMENTAL. Dt/grid estimate includes
  K. Start new run applies it; Continue retains existing state/scheme. Old configs
  default K=1. No implicit conversion of an old full-grid checkpoint into fast mode.
- Faster checkpoint restoration skips initialization noise that would be replaced
  immediately and adopts validated arrays without unconditional extra copies;
  ascontiguousarray retains correct C layout. Validation/pickle prohibition remains.
- Application checkpoint writing now uses uncompressed ZIP_STORED NPZ to reduce
  latency (larger files). Public solver.save defaults compressed=True for compact
  explicit Python saves. Both formats load; upload size limits remain unchanged.
- scripts/benchmark_engine.py adds --temporal-substeps. Added reusable deterministic
  scripts/check_section_convergence.py and portable benchmark evidence in
  benchmarks/section_delays_2026-12-02.json. README/MODEL document method and limits.

Measured completed round trips, nx=32, six threads, snapshots excluded:
- M120/K5, dt0.09729 ps, 47,807 samples, delay-only: **4.6748 s**, versus prior
  full-grid M600/K1 **21.1051 s** (~4.5x at matching temporal resolution).
- M120/K10, dt0.04864 ps, 95,615 samples, delay-only: **9.2888 s**, versus prior
  M1200/K1 **89.5430 s** (~9.6x, coarser material resolution).
- Full arm optics M120/K5: **5.09245 s**. No need to bypass optics for this method.
- These are DIFFERENT spatial approximations; not evidence of identical long-run
  mode-locking/collision dynamics. The time-scaling improvement requires fixed M.
- Baseline startup profiling M600: creation0.015 s, loading a partly populated
  compressed checkpoint0.097 s, full snapshot0.202 s, JSON1.4MB encoding0.034 s.
  Startup/loading were much cheaper than roundtrip calculation on this machine.
- Paired same populated fast-mode state: compressed36.02MB save1.139 s/load0.176 s;
  stored50.56MB save0.043 s/load0.034 s. Excludes analysis/browser rendering.

Validation: **75 tests passed** across numerical/native/worker/API tests (full
74-test suite passed, followed by six API tests including the newly added K>1
checkpoint workflow). New tests include exact whole-cavity impulse delays for
K1/2/5/10, analytic complex linear gain and lateral Fourier diffraction at several
section grids, nonlinear pulse refinement, Python/C agreement with returned full-
optics fields, partial section-history and FFT-cache checkpoint replay, compressed/
stored loading, v3 import, parameter bounds and API save/load. C warnings, Python
compilation, JS syntax/client polling checks and diff checks passed.

Controlled nonlinear single-pass numerical check (prescribed 10-ps intensity-FWHM
input ONLY in the test, no production pulse seeding), same dt0.09729 ps:
relative output-intensity trace L2 vs M600/K1 = 0.136% (M300/K2), 0.271% (M200/K3),
0.541% (M120/K5), 1.212% (M60/K10). This establishes refinement behavior for that
fixture only. It does not validate startup, coherent collisions, many-RT attractors,
shorter/higher-chirp pulses or spatial-mode selection. Known missing coherent grating,
material polarization, calibrated response and transport remain missing.

To use: save existing state, restart the server from .venv (native is rebuilt),
reload client; Setup: material sections120, time samples/section5 (or10), lateral32,
then Start new run. Reference K1 remains available for convergence. Check UI backend
c-fftw-cpu-4. User's active server/saved runs were not stopped or changed. Older /tmp
benchmark harnesses that inject archived libraries must not be reused with the
new State layout (ABI changed). No CUDA/GPU code added. Next scientific work is
longer nonlinear/collision/transverse convergence studies; next runtime target is
GPU or other validated propagators if these section approximations are inadequate.

## Optional larger text — 2026-12-02

Completed the user's accessibility request in the live HTML/JS client. A persistent
**Larger text +30%** toggle in the top bar increases all explicit CSS text sizes by
1.3, including controls, help text, navigation and canvas chart/heatmap labels.
Normal mode preserves previous sizes. The button exposes its state through
`aria-pressed` and is keyboard accessible; visible keyboard focus was added.

The browser preference uses localStorage key `diodesim.largeText` and is restored
on page load, independently of simulation configuration and saved states. Storage
failures still allow toggling for the current page. Toggling redraws cached charts;
it does not restart or modify a simulation or fetch diagnostic data. Larger mode
adds chart label space, a wider desktop sidebar and responsive wrapping/stacking.
Files: diodesim/web/index.html, app.css, app.js. Static Design mockups unchanged.

Validation: JS syntax and existing client progress checks passed; headless Chrome
verified 1.3 font ratios for body, heading, label, navigation and toggle, stored
preference and return to normal size. Desktop and narrow-screen static UI checked
for horizontal overflow. No native rebuild or server restart required; refresh the
browser to load the control. No new numerical issues; next step is user feedback
on readability with actual simulation data.

## Persistent left navigation — 2026-12-02

The live client's desktop sidebar now stays visible while the main page scrolls
(CSS sticky positioning, top:0, viewport height, aligned to the top of its grid
cell). It scrolls independently when its contents exceed the available height,
including with larger text enabled, so all navigation remains accessible on short
screens. Narrow-screen navigation retains its existing flow layout. Changes are
limited to app.css; refresh the browser to apply them. No server restart needed.
Validation: reviewed desktop grid, larger-text and mobile breakpoint interactions;
`git diff --check` passed. Next step: user feedback on scrolling and readability.

## Multi-round-trip RF spectrum — 2026-12-02

The user clarified that RF should resolve pulse repetition over 0–1 GHz, using at
least 5–10 cavity windows. Implemented a rolling ten-completed-RT output-intensity
record, copied once per RT by both Python and native callback paths. This records
actual successive extracted output, not a tiled single RT or intracavity spatial
snapshot. Partial startup records are not padded; until the first RT completes
there is no RF spectrum. At the default ~215 MHz cavity frequency ten RTs provide
~46.5 ns observation and ~21.5 MHz Fourier bin spacing. Fewer RTs during startup
have coarser bins. Mean subtraction and Hann windowing reduce leakage; Hann peak
width exceeds bin spacing and this remains unsuitable for narrow linewidths.

RF plot axis is now GHz, fixed at 0–1 GHz and -120–0 relative dB, normalized within
the displayed band. A caption shows collected RT count, duration, bin spacing and
last included RT. Temporal FFTs retain existing pause/explicit-analysis cadence;
completed RT previews reuse cached analysis with its original provenance. No new
within-RT graphics transfer, C ABI change, or per-time-step callback. Extra storage
is ten scalar float64 intensity arrays (~8 MB at 100,000 samples/RT), not complex
lateral fields; configuration memory estimates include it.

Checkpoints include rf_history and rf_windows as an optional schema-3 extension.
Older checkpoint formats still load and collect fresh RF history upon continuation.
New checkpoints retain the rolling ring and chronological position exactly. Native
engine does not need rebuilding. Restart the Python server and refresh the browser
to use this change; user server and existing saved states were not touched.

Added tests for a subharmonic requiring multiple RTs, ring wrapping, checkpoint
replay, startup/partial RTs and old checkpoint loading. Extended native/Python
trajectory comparison to RF records; legacy-checkpoint fixtures omit the new array.
MODEL.md updated. Next: assess RF plots on user runs; longer configurable records
or calibrated detector response could be added if needed.

Validation completed: **77 tests passed**, including HTTP/worker, RF, native/reference,
checkpoint and performance-path tests. JS syntax, existing client numeric-progress
checks and diff whitespace checks passed. HTTP tests used temporary server sockets
outside the sandbox; the user's active server was not restarted.

## Higher-resolution RF with grouped samples — 2026-12-02

User requested 10x finer RF resolution, then explicitly approved combining roughly
1,000 consecutive samples to reduce storage/FFT cost. Completed the interrupted
100-RT history change with reduced scalar intensity sampling. The full observation
span is still 100 actual completed RTs (~465 ns at 215 MHz), giving ~2.15 MHz bin
spacing. The spectrum sends every bin in 0–1 GHz to the chart. Startup reports the
shorter actual record; no repeated RT or zero-padding claims additional resolution.

`config.rf_sampling` targets ~1000 input samples/bin, limits spacing to ~50 ps on
coarse solver grids (never invents finer dt), and includes reduced history/filter
memory in configuration estimates. Three streaming causal moving averages before
bin averaging suppress aliases. Cumulative sums give O(N) collection once per RT,
not per timestep. Fractional bins handle non-divisible RT sample counts with uniform
sampling and no discarded remainder. Filter tails cross RT boundaries. This is a
finite filter/detector response, not an ideal brick-wall filter; at 50 ps bins its
combined response attenuates 1 GHz by ~0.14 dB and delays intensity ~100 ps. No
calibration correction is applied; RF power remains relative dB within the band.
C core, diode dt and full-resolution output/pulse/optical diagnostics are unchanged.

RF ring and three filter tails are checkpointed (optional schema-3 array extension,
21 entries). Older full-rate ten/100-RT rings import chronologically through the
reducer; missing pre-record filter history starts at zero. Old records without RF
start collecting anew. New checkpoints resume filter/history exactly. C ABI remains
unchanged. Server restart and browser refresh needed; no C rebuild. User server
was not restarted and existing checkpoints were not altered.

Measured locally with 95,615 inputs/RT: 96 stored samples/RT (~996 inputs/bin), RF
history 76,800 bytes + filter tails 23,856 bytes. Collection averaged ~3.54 ms/RT
(10 synthetic windows); 100-RT reduced RF analysis ~0.47 ms (synthetic filled ring).
These are diagnostic-only microbenchmarks, not full solver timing guarantees.

Tests cover 100-RT frequency spacing/subharmonic detection, ring wrapping, raw
checkpoint conversion, exact reduced-filter checkpoint continuation, coarse-grid
sampling limits and alias suppression (>80 dB for the tested out-of-band tone while
preserving a 0.43 GHz tone). MODEL.md and the RF caption now describe this behavior.
Next: inspect user spectra after enough round trips; longer records or adjustable
detector bandwidth can be added later if required.

Validation: **81 tests passed**, including native/Python trajectories and HTTP
checkpoint workflows. JS syntax and numeric-progress client checks passed;
`git diff --check` passed. No server or simulation configuration was changed by
verification (HTTP tests used isolated temporary instances).

## macOS C engine build — 2026-12-02

`python -m diodesim.build_native` now supports Apple Clang on macOS. It finds
Homebrew FFTW and libomp, passes OpenMP through Clang's preprocessor driver flag,
and links a Mach-O dynamic library at the existing `diodesim/native/engine.so`
path. The build targets the active Python architecture and uses that NumPy
installation's random library. Both platforms publish the binary atomically
after successful compilation. The Linux toolchain flags and native ABI are
preserved. README documents the macOS prerequisites and rebuild command.

Built and loaded ABI 4 on Apple Silicon with Apple Clang 21, Anaconda Python 3.11,
NumPy 1.24.3, FFTW 3.3.11, and libomp 23.1.7. All 20 native tests passed, including
threaded trajectory comparison and checkpoint continuation. The full run passed
76 tests. Five HTTP tests were blocked by the sandbox's localhost socket
restriction and approval to rerun them outside it was declined. Linux and Intel
macOS builds were not exercised in this session.

Next: restart DiodeSim from the Python environment used to build the engine and
confirm the UI reports C / FFTW CPU engine. No running server was restarted.

The workspace `.venv` uses NumPy 2.4.6 while base Anaconda uses 1.24.3. The
checkout has one `engine.so`, and the loader checks that its build-time NumPy
version matches the runtime version. Rebuilt using `.venv/bin/python` and
verified the server's spawned simulation worker reached the paused state using
`c-fftw-cpu-4`. Start with `DIODESIM_BACKEND=c .venv/bin/python -m diodesim`.
Rebuild with the intended interpreter if switching environments. The worker
check used temporary data and did not open an HTTP socket.

## Strong moments captured inside the diode — 2026-12-03

The user requested snapshots during pulse passage, rather than only end-of-RT
maps: rank total diode intensity at every step, retain 2–3 distinct moments with
at least ~10 cm separation, and inspect both directions together for collisions.
Implemented in both numerical engines and the live Inside the diode UI.

- Every updated timestep ranks sum(|E+|²+|E−|²) over the whole simulated x,z diode
  grid. This is proportional to a spatial intensity integral on the uniform grid,
  in normalized units; it is not calibrated power or coherent standing-wave
  intensity. No extra random numbers or changes to optical/material feedback.
- 10 cm means 100 mm/c = ~333.56 ps of vacuum propagation. Candidate time bins
  are at most ~166.78 ps (~5 cm); each bin keeps its exact maximum, timestamp,
  forward/backward intensity maps and carrier fraction simultaneously. All dt
  samples are scored; this is not coarse temporal sampling of pulse peaks.
- At each completed RT, choose up to three candidates by descending score,
  suppressing neighbors within 333.56 ps, also across the circular RT seam.
  The global maximum is exact. Secondary picks are approximate: a bin retains
  only one candidate, so no promise of exact constrained top-3 over all samples.
  This bounded-memory tradeoff was explained in commentary and in the UI.
  Zero light yields no invented event. Ranking does not guarantee a collision;
  forward/backward totals are shown for assessing each selected moment.
- New `captures.py` handles Python collection, selection, payload and restoration.
  C sums intensity during its existing row update, with deterministic row sums;
  a paired snapshot is copied only when a bin's record increases. There are no
  new per-step Python callbacks, nor within-RT chart transfers. `native_backend`
  publishes selected moments from the usual RT callback.
- The moment selector defaults to strongest, allows other selected moments or
  current/end-of-RT state. Both optical maps, carrier map and lateral slice change
  together. The optical maps now share a color scale so directional strength can
  be compared. Exact time, RT-relative time and ranking method are visible. Running
  previews spatially subsample captured maps; pause shows full spatial resolution.
- Added four checkpoint arrays: candidate scores/steps/maps and completed maps,
  plus metadata for selected events and collection start. Existing schema3 gains
  a 25-entry optional extension; solver equation version stays4. Partial RT
  capture state resumes exactly. Old checkpoints without captures are readable;
  if restored mid-RT, publication waits for the next fully observed RT.
- C ABI bumped to5 (`c-fftw-cpu-5`), State pointer array34, including capture
  buffers and per-row scratch. Rebuilt engine.so with .venv NumPy. Requires server
  restart and browser refresh; user server was NOT restarted. Old loaded libraries
  are unaffected until restart. README.md and MODEL.md updated for current ABI.
- Capture memory is O((bins+3)*3*nz*nx), included in estimated-state budget:
  ~2.86 MB for M120,nx32, ~28.6 MB for M1200,nx32 at the default cavity period.
  Candidate buffers and completed maps increase checkpoints and boundary payloads.

Verification: synthetic multiple peaks test confirms strongest selection, neighbor
and seam suppression, simultaneous fields/carriers, no dark-field events and
retention of completed results during the next partial RT. Python/C tests compare
capture arrays and selected steps; checkpoint tests cover partial-RT exact replay
and old mid-RT restore. Real headless Chrome exercised moment1/moment2/current
selection and all existing navigation/checkpoint/sweep workflows with no JS errors;
reviewed /tmp/diodesim-browser-checked.png. Client numeric-only progress tests pass.
A matched one-RT C benchmark (M120,K5,nx32,delay-only) gave baseline5.1295s vs
capture4.7812s; this single noisy pair cannot establish overhead or a speedup.
It DID confirm bitwise identical plus/minus/carrier/output arrays with capture
collection compiled in vs removed. No solver equation or propagation changes.

Outstanding: secondary-event selection is intentionally approximate and high total
intensity need not mean balanced counterpropagating pulses. The backend still lacks
coherent carrier-grating coupling. Next: user evaluation of captured pulse/collision
moments in longer runs; a separate balanced-overlap ranking could be considered if
requested. Do not present these captures as averages, seeded pulses, or evidence
that the omitted coherent coupling is modeled.

Final validation: **86 tests passed** after the legacy partial-RT handling was
added. Native library built successfully; JS syntax, numeric-progress client checks,
real-browser workflow and whitespace checks passed. Only temporary test servers
were launched and stopped; the user's server and saved runs were left in place.

## macOS editor include paths — 2026-12-04

Configured local VS Code C/C++ IntelliSense for Apple Clang with the Homebrew
libomp headers and NumPy headers from the workspace `.venv`. The machine-specific
`.vscode/c_cpp_properties.json` is ignored by Git. The same settings passed an
Apple Clang syntax check of `engine.c`. The editor's live diagnostics were not
observed. Update the local NumPy include path and version define if the workspace
Python environment changes.

## Optical maps around the diode facets — 2026-12-04

Extended both instantaneous optical intensity maps and the lateral slice selector
to cover one chip length on each side. The default axes span −5 to +10 mm, with
facets marked at 0 and 5 mm. The carrier map and strongest-moment ranking remain
chip-only. The extension is available for selected moments and the current state.

The exterior assumes clear air. Reconstruction uses complex facet traces,
vacuum travel times, half-section timing offsets and free-space paraxial
diffraction. Incoming fields are reconstructed from their later facet samples,
using returns already determined by the arm buffers when needed. These
are diagnostics only and do not change cavity propagation. Unavailable data
are gray. The exterior uses up to 128 z cells per side and the existing x grid.
The complex64 trace budget is 64 MB; finer time grids can be thinned for this
display, with the recorded spacing shown in the panel. For M1200, K1, Nx32,
the trace adds about 49 MB at ~0.097 ps sample spacing.

Both engines collect facet traces; C ABI is 6 and the macOS engine was rebuilt
with the workspace .venv. Schema-3 checkpoints now have 27 arrays including
the traces and completed exterior intensities. Prior snapshots retain their
inside-chip maps and show exterior data once new facet traces are collected.
No user server or saved run was restarted or modified.

Verification included the native/Python comparison, arm lookahead across a
filter cache refill, old checkpoint loading and partial-round-trip continuation.
The HTTP suite and Chrome smoke test passed with temporary services. The browser
checked both exterior slices and all captured/current modes. After refining
half-section timing, non-HTTP tests and focused timing checks were rerun.
Next: restart the server and inspect the extended maps on a representative run.

## Navigation background during calculation — 2026-12-04

The left navigation pane turns dark orange during live calculation or an active
sweep. It returns to its usual color once the server reports a pause or completion.
The client uses existing status polls. Numerical progress events still leave the
plots alone. No backend changes. Refresh the browser to load the updated client.

## Optical spectrum wavelength view — 2026-12-04

Output diagnostics has a horizontal-axis selector for the optical spectrum.
Frequency offset in THz is the default. Wavelength in nm uses the active
snapshot's carrier wavelength and displays the existing relative power per FFT
bin in increasing wavelength order. Vertical grid lines are 1 nm apart where
they fit, with finer or coarser spacing selected according to range and plot
width. The selector redraws the current optical plot in the browser. Spectrum
exports and saved-run comparisons retain their frequency-axis data.

All 91 pytest tests passed, and the browser smoke test exercised both modes.
Focused JavaScript checks verified conversion, ordering, rejection of nonpositive
absolute frequencies, and grid spacing for narrow and wide ranges. No outstanding
issue was identified for the selector. Refresh the browser to load the control
on an existing server.

## Browser tab icon during calculation — 2026-12-05

The browser tab uses an orange version of the DiodeSim icon during an active
simulation or sweep. The icon follows the same polled status as the sidebar
and returns to its usual color on pause or completion. The client changes the
favicon URL only when the indicator changes. Inactive tabs may update later
when the browser slows background polling. Refresh the page to load the icon
switching on an existing server.

The client progress test covers icon switching, active sweep states, and
repeated in-progress polls. A two-tab Chrome check verified that Chrome
fetched the orange icon and the app restored the normal icon after completion
while the other tab was active.

## macOS and Linux run guide — 2026-12-05

Added `HOW_TO_RUN.md` with project environment setup, local startup and
checkpoint instructions, the optional native build, sleep prevention, and
performance checks. The guide uses the project virtual environment for both
build and launch. Debian is the Linux package example, and the Linux
keep-awake command applies to systemd-based machines. No application changes
are required. Checked shell syntax and the server's documented command-line
flags. The guide is the starting point for setup on another machine.


## Independent optical geometry workbench — 2026-12-06

User requested an initially independent tab to investigate spherical/cylindrical
lens and flat-mirror geometry in both arms, with slow horizontal and fast vertical
Gaussian beam views. Implemented **06 · Optics test bed**. No solver, server API,
C ABI, propagation or checkpoint changes. Refresh the browser; no native rebuild
or server restart is necessary for this frontend change.

Clarification: asked whether ~30° fast divergence is full or half angle. User
answered **not yet known; keep adjustable**. The tab defaults to 30° full 1/e²
angle and allows interpreting the entered values as full or half angles. These
are two transverse axes of one beam, not two polarizations. All defaults beyond
known chip/wavelength/8mm focal length are illustrative, explicitly labeled.

Implementation:
- `diodesim/web/optics-model.js`: pure standalone q/ABCD model (also Node-testable).
  Waist at each facet, M²=1, paraxial air propagation, ideal thin lenses, flat
  mirror followed by return through lenses in reverse physical order. Four
  independent source/axis combinations; cylinders default to slow-axis power.
- `optics.js`: independent UI, SVG Gaussian envelopes with adaptive waist samples,
  editable controls and no network/API calls. Persists localStorage key
  `diodesim.optics.v1`; exports/imports separate optics JSON. Invalid inputs retain
  the last valid drawing. Global simulation mutation controls are hidden in this
  tab, and geometry still works if the simulation API is unavailable.
- Editable wavelength, diode length, physical full opening width/height, per-arm
  mirror distance, per-arm/per-axis divergence or waist radius, and two lens slots
  with type, powered axis, position and focal length. Positions are positive
  outward distances from each own facet; negative focal lengths are supported.
  Lens order follows position, not slot index. Copy-left-to-right button included.
- Physical aperture size is not automatically Gaussian waist size. At 1064nm,
  30° full paraxial Gaussian divergence implies diameter~2.59µm, not1µm. The UI
  explains the linked waist/divergence and flags mode/opening mismatch. High-angle
  fast-axis predictions are approximate; no claim of high-NA or vector accuracy.
- Settings panel scrolls independently alongside the drawings on wide screens;
  responsive single-column layout on narrower screens. Both axes show solid
  outgoing and dashed orange reflected-return envelopes, both mirrors and lens
  positions. Inactive-axis cylinders are gray dashed. Boundaries are ±w at1/e²
  peak intensity. Lens icon heights are schematic, not clear apertures.
- Whole-cavity/facet-region views, optional shared transverse scale and true equal
  mm aspect ratio vs explicitly stated transverse enlargement. Numerical readings
  show source diameter/full divergence, mirror outgoing diameter, return diameter
  at facet and round-trip ABCD matrices. Hover uses nearest plotted beam sample.
- Source is assumed to have its waist at the facet. Chip interior is shaded and
  untraced (waveguide geometry not modeled). This is launched-beam propagation,
  not an eigenmode, stability or mode-matching solver. No apertures/aberrations,
  refractive facet model, diode gain, temporal dispersion or grating optics yet.

Validation: `node tests/optics_model.js` covers analytic free propagation, flat
return over twice the arm length, thin-lens q law/width continuity, ABCD equivalence
and determinant, cylinder axis isolation, independent arms, input conventions,
source/aperture distinction, ordering and invalid geometry. Existing client progress
checks and six HTTP tests passed. Headless Chrome passed both the existing complete
simulation workflow (now six tabs) and new `tests/browser_optics.py`: independent
edits leave server step/config unchanged, lenses affect the correct axes, invalid
input retains drawing, full/half convention, return/view/aspect settings, copy,
local storage/reload, 1700/1100/390px layouts, 30%-larger text and blocked API mode.
No JS exceptions. Inspected `/tmp/diodesim-optics-browser.png` visually. Test servers
and Chrome were isolated; user's server/saved runs were untouched. Browser tests
require websocket-client and Chrome CDP, same as existing smoke test.

README.md and MODEL.md describe usage and assumptions, with a primary optics-vendor
reference for Gaussian conventions. No new dependencies or backend rebuild.
Next: user review/tune measured lens positions, angle conventions, source waist
and any astigmatic offsets. Add calibrated lens/NA or cavity-mode analysis only
after deciding the optical prescription and required model accuracy.


## Optical arm delays, ABCD results and meetings — 2026-12-06

User requested derived results from the independent optical geometry: facet exit
and return timing of each arm, full arm ABCD, facet→mirror ABCD for later camera
mapping, and pulse-meeting positions anywhere inside or outside the diode. Added
these to the optics tab only; no values are applied to simulation/solver/C code.

Clarified relative timing: user chose **use another spacing; keep adjustable**.
No replacement numerical spacing was specified. Added the explicit **Pulse spacing
/ cavity round-trip time** input, 0<f<1; 0.5 is only the initial editable example.
Geometry does not fix pulse phase. Two possible meeting locations are supported
and shown when f differs from0.5; equally spaced pulses give the single optical
midpoint. Do not describe a half-RT separation as a user-confirmed physical fact.

Model/UI changes:
- Source control adds independent diode group index ng, default3.5 (estimate).
  It affects timing only, not free-space Gaussian q or arm matrices.
- `trace().oneWayMatrix` is captured before mirror reflection/return;
  `.matrix` stays full facet→mirror→facet. Active lenses are included in both.
  Four visible matrix-table rows show left/right slow/fast matrices, each as an
  A B / C D block: A,D dimensionless, B mm, C mm⁻¹. Copyable values remain under
  beam-size details. No application to main simulation or unit conversion there.
- `timing()` returns each arm's one-way and facet-return time, chip transit,
  full cavity period, 1/T frequency, assumed pulse separation and meeting positions.
  Speeds: air c=.299792458 mm/ps, chip c/ng. Ideal zero-thickness lenses add no
  delay; moving a lens or varying f at fixed mirrors changes ABCD but not axial
  travel time. Glass/coating/grating/gain group delays remain unmodeled.
- Define S=aL+ngL+aR; T=2S/c. Ring folding gives collision optical positions fS
  and (1−f)S from the left mirror. Convert piecewise through air/chip/air to
  physical z; no clamping to the diode. Report region/facet and offsets from
  diode center and left facet. Mark positions with pink dotted lines in both
  beam views. These are hypothetical pulse-center trajectories, not dynamics.
- For f=.5 and an interior collision, z_center=(aR−aL)/(2ng). Tests cover symmetric
  center, 10mm arm asymmetry within chip, 50mm asymmetry outside either side,
  exact facet cases and .25/.75 spacing yielding two collision points.
- Optics-file validation upgrades old version1 configurations with timing defaults
  and preserves lens/mirror tuning; imports and local storage use normalized data.
  Matrix formatting now preserves small nonzero values using significant/scientific
  digits instead of rounding them to zero at six decimal places.

Verification: standalone Node model checks pass (q/ABCD equivalence at mirror and
return facet, determinant, bare air distances, group delay, arm/cylinder isolation,
collision formulas/regions and parameter validation). Existing numeric-progress
checks pass. Both existing full browser workflow and extended optics browser test
passed with isolated server/Chrome: result tables, matrix rows, changing delays,
inside/outside/two collisions, ng isolation, lens changes with invariant delays,
server-state independence, persistence, narrow/large-text layouts and API-offline
operation. No JS exceptions. Reviewed /tmp/diodesim-optics-browser.png. README.md
and MODEL.md updated. No Python/C/backend changes or rebuild; refresh browser to
load. User server and saved simulations were not restarted or modified.

Next: user sets their pulse-spacing assumption and calibrated group index; inspect
ABCD/delays with measured geometry before discussing application to the simulation.
Actual pulse formation, coherent collisions and group-delay calibration remain
separate scientific work.


## Apply optical geometry to the simulation — 2026-12-09

User authorized using Optics test-bed arm distances for delays, full facet-return
ABCD for field propagation, and one-way ABCD for mirror profiles. Confirmed:
**integrate the slow axis only**, leaving fast-axis geometry in the test bed.
This entry supersedes earlier statements that optics results are never applied.

Completed implementation:

- Optics tab has **Stage geometry for new simulation**, which validates/stages
  a draft and opens Setup. **Start new run** applies it; ordinary bench edits,
  staging, or Continue do not change an existing run. The user's tuned optics
  live in their browser; no attempt was made to replace/read that stored geometry.
- Staging copies mirror/lens prescription, wavelength, group index, total chip
  length (preserving the existing gain/absorber ratio), and slow-axis physical
  stripe width. Computational width is enlarged if needed to cover the stripe.
  It selects full arm optics. Source waist/divergence, fast-axis fields and assumed
  pulse spacing are not imposed on the noise-started simulation.
- Config adds optional `optics_geometry` (version1 canonical nested prescription)
  and independent bool `temporal_filter_enabled`. Backend validates prescriptions
  and recomputes matrices in SI; client table values remain mm based.
- Each arm gets `round(2*mirror_mm/c/dt)` air delay independently. Full discrete
  round trip adds two chip transits (`2*nz*temporal_substeps`). Derived frequency
  and nominal equal-spacing collision midpoint replace the old controlling
  frequency/collision values; UI disables those and legacy B/C inputs when linked.
  Actual pulses and collisions remain free outcomes. Group-delay rounding errors
  and ideal period are exposed in derived data. Ideal lens glass delay is zero.
- New `arm_optics.py` builds one-way/full matrices and precomputes general complex
  field operators: padded angular-spectrum/scaling/chirp decomposition, or Collins
  quadrature near a Fourier plane/when well sampled. This acts on arbitrary sampled
  fields, not a Gaussian fit, and never renormalizes lost power. See MODEL.md for
  signs, units, bandwidth/window limitations. Arm filters apply these maps in the
  existing block cache; old separate C phase is disabled to avoid double action.
- Mirror fields use the full one-way map and a distinct wider Nx-point x grid
  estimated from input spatial/angular extent. Native and Python profile/moment
  accumulation use per-channel x/kx. Mirror M² sampling warnings are exposed.
  Mirror averages are projections of outgoing-facet samples during the reported
  RT window, **not a separately retarded mirror-time record**. No arbitrary
  half-arm temporal grating filter is assigned to that plane.
- Default retains existing left temporal GDD/bandwidth filtering; a checkbox and
  setup selector allow bypass while spatial maps stay active. A previous optional
  async question about keep/bypass had no answer at implementation time; user can
  select either. Delay-only mode still bypasses spatial/temporal optics and mirror
  loss, but uses physical geometry timing when linked.
- Near-diode clear-air diagnostic stops at the first active lens to avoid fictitious
  free propagation through optics. Future return previews avoid duplicate C phase.
- Checkpoints/config exports preserve geometry and filter flag. Operators rebuild
  deterministically on load; schema3/solver version4 kept, no new archive arrays.
  Old checkpoints lacking these fields retain legacy timing/B/C/filter behavior.
  Saved-run comparisons now serialize nested geometry instead of [object Object].
  Collision-coordinate sweeps reject linked geometry, since that input no longer
  changes delay; mirror-distance sweeps are not yet offered.
- Native ABI bumped **6 → 7**, engine `c-fftw-cpu-7`. Independent channel coordinates
  and one-way mirror matrices added to state pointers. Native library rebuilt with
  `.venv/bin/python -m diodesim.build_native`. User server not restarted or modified;
  restart it and refresh the browser to load the update.

Verification: new `tests/test_arm_optics.py` has 17 passing tests: JS/backend matrix
agreement, mirror-controlled timing, complex Gaussian amplitude/phase/width and
integrated power across Nx32/64/128, imaging parity/Fourier map, arbitrary-field
linearity, C/Python trajectory agreement, exact impulse timing at K1/2/5, and both
geometry and old-format checkpoint continuation. Existing Node optical-model and
scalar-progress tests pass. Isolated Chrome passed complete simulation smoke test
plus optics controls, responsive/large-text layouts, offline bench use, explicit
staging with no current-state change, and a new geometry-linked run/mirror scales;
no JS exceptions. Test servers/data/Chrome were isolated from user processes.
Initial sandbox suite passed numerical tests but blocked socket fixtures; these
HTTP tests passed when rerun with socket permission. Final full suite: **108 passed
in 61.94 seconds**, with socket permission for isolated HTTP fixtures.
README.md, MODEL.md and HOW_TO_RUN.md updated.

Outstanding scientific/numerical issues and suggested next steps:

- Enter measured optical prescription, verify true unfolded grating path lengths,
  and calibrate group/phase index. The current on-axis air distances exclude glass,
  coatings and grating group delays; ideal spherical/cylindrical lenses are infinite
  aperture, achromatic and paraxial. Fast axis remains illustrative.
- Converge Nx and computational window for returned field, loss, wavefront and M².
  Finite-grid truncation/anti-alias projection must be separated from physical
  soft filtering. Extreme maps may reject excessive required padding. Dense spatial
  maps cost O(Nx²) per time sample; benchmark before large production runs.
- Grating dispersion stays lumped on complete left-arm return, with no angular
  dispersion or spatial–spectral coupling. Exact temporal camera records/coupler
  plane need additional optical placement data.
- Core semiconductor limitations remain: no coherent carrier grating, explicit
  polarization dynamics or calibrated material bandwidth. This update addresses
  external spatial propagation and timing, not those collision mechanisms.
- Future conveniences: mirror-distance sweeps, load active geometry back into
  bench controls, optional actual retarded mirror sampling, measured apertures.


## On-demand diode pulse animation — 2026-12-10

User requested a **Record on next roundtrip** button above the Forward intensity
card in Inside the diode. Record only on request, retain the top three strong
moments with ±50 ps windows at the finest simulation time step, pause when the
recorded RT finishes, then play/scrub both directions on existing diode charts.

Explicit answers to clarification:

- **Clip the window at round-trip boundaries**, rather than extending into the
  adjacent RT.
- **Record the next complete RT after the current one finishes**, retain the
  existing **10 cm minimum separation**, and keep recordings **temporary until
  replaced or server shutdown**. From an already paused boundary, the immediately
  following RT is the next complete RT. Pressing Record also starts it.

Completed:

- Added Record button, target/build status, moment selector, **Play beam intensity**
  / Pause playback, **Previous frame**, **Next frame**, time slider with absolute
  and peak-relative time, playback rate, and **Return to snapshots**. Slider step
  is exactly one solver dt. Both intensity maps and the lateral slice update;
  synchronized carrier frames are also included so that chart is not misleading.
  Normal chart snapshots remain available. Playback does not advance the solver.
- New `diodesim/animation.py`: at the selected RT's starting boundary, save a
  temporary uncompressed checkpoint. Run that RT normally and pause its live
  state. Use existing separated `capture_events` to choose up to three centers.
  Replay from the seed in an independent solver and extract only the selected
  windows, preserving fields/RNGs of the live simulation. No movie data or seed
  checkpoints are created during ordinary, unrequested round trips.
- Frame indices are inclusive `[max(start,p-floor(50/dt)),
  min(end,p+floor(50/dt))]`, including the seed's exact starting-boundary state
  where needed. Thus samples stay inside ±50 ps and inside that RT, with no
  temporal/spatial decimation. Peak-ranking method remains the existing exact
  global strongest / approximate separated secondary bin candidates; it is not
  replaced by a claim of exact constrained top-three ranking.
- FrameSink stores float32 `[frames,3,nz,nx]`: forward intensity, backward
  intensity, normalized shared carriers. All physical calculations remain
  complex128/float64. Disk mmap avoids holding entire clips as RAM/JSON arrays.
  Per-clip optical maximum provides constant shared colors through playback;
  the existing explicit fixed-scale preference still takes precedence.
- Native ABI bumped **7 → 8**, backend `c-fftw-cpu-8`; optional record_count and
  four sink pointers added. C copies each selected step directly into mapped
  output during replay. Reference Python records at the identical completed-step
  point. Unrequested native runs only test a zero record count, with no frame
  allocation/copy. Native library rebuilt using the project virtual environment.
- Worker supports record arming, overrides previous run target with the selected
  RT end, and status `recording` while the live solver is frozen for replay.
  HTTP commands/progress are serviced at safe callbacks; state replacement is
  blocked during building. **Pause cancels an armed recording**. New-run/load/import
  remove a movie; ordinary Continue retains it until replaced.
- API: POST `/api/record`, GET `/api/recording/frame?id=...&clip=...&frame=...`.
  A frame is binary float32 in the documented field order. IDs/indices are
  validated; stale IDs cannot read a replacement movie. Full movie arrays are
  never included in regular state polls/snapshots or saved checkpoints. Metadata
  accompanies graph revisions; unchanged-revision polls omit it as well as maps.
- New `web/animation.js`: fetches frames on demand, with request cancellation and
  generation checks for rapid scrubbing. Bounded browser cache (up to eight frames
  / ~16 MB, apart from a single larger frame); frames are never skipped during
  playback, which slows for actual fetch/render time. Only diode charts redraw
  per movie frame. No exterior air fields are invented; playback shows the diode.
- Budget checks before arming: estimated upper-bound frame size <=8 GB, plus
  sufficient free temporary disk for frames/checkpoint. Estimate is visible before
  pressing Record. Full grids can require gigabytes; this is on-demand only.
  A parent-owned temporary root also cleans files if worker shutdown requires
  termination. Movies are not portable checkpoints and are cleared on shutdown.
- README.md, MODEL.md and HOW_TO_RUN.md describe workflow, clipping, replay costs,
  precision, storage, and ABI. No added dependencies. User server/saved simulations
  were not restarted or overwritten. Restart server and hard-refresh browser to
  load the new code; native engine already rebuilt on this computer.

Verification:

- New numerical tests compare every selected original and replayed frame in both
  backends, include clipped boundary frames, verify live fields/output/RNG identity,
  test sink transparency, budget/empty cases, stale IDs/indices and file cleanup.
- HTTP tests cover automatic pause, binary peak-frame agreement with existing
  snapshots, lazy data delivery, movie retention on Continue, replacement/reset,
  and arming during an active run for the following complete RT.
- Existing scalar-only progress test initially detected extra idle metadata keys;
  corrected idle progress to preserve its original minimal event format. Added
  explicit coverage that unchanged-revision polls omit movie metadata/arrays.
- Isolated headless Chrome passed all existing smoke + optics workflows and new
  `tests/browser_movie.py`: recording, pause, synchronized maps/peak agreement,
  play/pause, one-dt stepping, scrubbing without stale responses, moment selection,
  snapshot restoration, Continue, narrow/large-text layouts, no JS exceptions.
  Inspected `/tmp/diodesim-movie-browser.png`. User server was not touched.
- Node optics model and client progress tests pass. Full regression suite:
  **115 passed in 38.32 seconds** (`DIODESIM_THREADS=2`), with local socket permission
  for isolated HTTP fixtures. Final HTTP/progress checks after metadata polling
  refinement: **10 passed**.

Outstanding / suggested next steps:

- User review with an established pulse train and their preferred fine dt; first-RT
  movies may show noise rather than formed pulses, as expected.
- Recording temporarily needs a second solver state and roughly one RT of replay
  computation. Large fine grids also need the estimated disk storage. Optimize
  only if profiling shows this requested operation is problematic.
- Movie frame precision is float32 for display; raw coherent fields/phases and
  exterior fields are not movies. Add exports/exterior animation only if requested.
- Physical limitations and optical calibration tasks in the preceding entry remain.


## Include surroundings in diode movies — 2026-12-10

User corrected the intended animation extent: show **the full diode and its air
surroundings on both sides, exactly as in the single-snapshot view**. This supersedes
prior diode-only movie scope; all earlier timing, clip selection and temporary
recording decisions remain.

Completed:

- `Recording.build` reconstructs the existing near-facet fields at every selected
  frame via `nearfield.reconstruct`, after the independent solver replay. It uses
  the same facet trace/interpolation, diffraction, incoming-return previews, first
  active lens/short-arm limits and unavailable-data handling as static snapshots.
- Movie extent is one chip length of air per side: z from −L to 2L, with the diode
  at 0..L. Exterior longitudinal sampling is the existing `near_cells=min(nz,128)`
  per side. Frame time spacing is still the finest solver dt; exterior accuracy
  still reflects the reported facet trace sampling, as it does in static views.
- Additional float32 disk map `[frames,2,2*near_cells,nx]` holds exterior forward
  and backward intensities. API frame bytes concatenate the original diode
  `[3,nz,nx]` maps with that exterior block. Metadata adds `near_shape` and
  `near_field` (z coordinates, samples per side, trace dt). No movie arrays are
  added to polling responses or checkpoints.
- Client decodes exterior fields into the same near-field shape as snapshots;
  NaN/unavailable rows become null and display gray. Both optical maps and exterior
  lateral slices animate. Carrier frames stay confined to material, as before.
  Per-clip fixed optical maxima now cover both diode and air intensities.
- Server/UI budget estimates, stored byte counts and cleanup include both files;
  the existing 8 GB recording cap remains. Ordinary runs acquire no extra movie
  computation/storage; only requested clips reconstruct these frames.
- Updated UI hints, README.md, MODEL.md and HOW_TO_RUN.md to describe expanded
  extent and binary layout. **No C or ABI change** for this correction (ABI 8);
  restart the server and hard-refresh the browser, no new C rebuild required.

Verification:

- Both backend movie tests compare every exterior frame with snapshot reconstruction,
  including RT-edge clipping, and verify live fields/RNGs remain unchanged.
- New full/delay-only tests check late incoming previews before RT end and gray
  regions beyond a lens. Numerical movie tests: **7 passed**.
- HTTP test compares binary exterior peak maps and z coordinates with existing
  captured snapshot fields. Browser movie checks now verify exterior z ranges,
  both surrounding slice positions and complete heatmap extent.
- Final full suite: **117 passed in 40.17 seconds** (`DIODESIM_THREADS=2`).
  All isolated browser smoke, optics and movie workflows passed with no JS
  exceptions. Inspected `/tmp/diodesim-movie-browser.png`: both optical maps span
  −L..2L with facet markers, and the exterior slice displays recorded data.

Next: inspect an established pulse train in the expanded view. Near-field accuracy,
coarse facet trace warnings, finite lateral windows and ideal optics limits remain
those of the snapshot diagnostic; no additional physics was introduced here.


## Physical carrier–photon accounting discussion — 2026-12-14

User identified that stimulated carrier depletion must match photon creation in
both beams, and injection current integrated over time must map to photon number.
Confirmed from source: the normalized prototype does NOT enforce that accounting.
Gain depletion is I_opt*N/Sg, while optical intensity gain is gg*(N-0.3); at the
instantaneous transparency population N=0.3 the latter is zero but depletion is
nonzero. Arbitrary saturation scales/field normalization and current/(current+1 A)
pump mapping also prevent an absolute current-to-power interpretation. This is a
model limitation, not a missing factor of two in field amplitude propagation.

Requirement for a future calibrated model: use the same signed stimulated exchange
rate for loss of electron–hole pairs and creation of photons summed over both
propagation directions; absorption reverses that exchange. Injection supplies
eta_inj*I/q pairs/s. Recombination outside modeled beams, leakage, carrier extraction,
transport and optical boundary fluxes require separate accounting. At narrowband
1064 nm, photon energy hc/lambda ~1.87e-19 J and hnu/q ~1.165 J/C, hence 1 A of
net current actually converted by stimulated emission corresponds to ~1.165 W
of optical generation averaged without carrier storage change. Total drive current
is not generally identical to this stimulated-equivalent current; pulses can draw
stored carriers. Electrical input power is VI, distinct from photon-generation
power. Do not count an electron and a hole as two emitted photons.

No solver equations were changed during this discussion. Next: agree on absolute
field/carrier normalization and active volume/vertical overlap, define a common
stimulated gain/absorption law, then design a discretely conservative update and
verify local/global carrier–photon ledgers before fitting experimental values.


## Transparency-referenced population and spontaneous emission — 2026-12-14

User proposes signed N relative to zero net stimulated gain, rather than bounded
0..1 occupation, and requests spontaneous-emission consideration. Discussion:
this reference is optical transparency at a chosen wavelength/temperature/bias,
not generally thermal equilibrium. A suitable variable is N=n_actual-n_tr; it may
be negative but absolute carrier density must stay nonnegative. Near transparency,
g_modal ~ a*N (with confinement consistently defined). Stimulated emission/absorption
should drive N toward zero: positive N supplies gain and depletes; negative N
absorbs and increases; N=0 has balanced net stimulated exchange.

A coordinate shift alone does not repair the existing energy imbalance. Physical
n_tr/active volume are still needed for absolute current conversion and nonlinear
recombination. Carrier loss from total spontaneous recombination must use the
absolute population, not sqrt(signed N); it remains nonzero at transparency. Only
the fraction coupled to modeled guided directions/band contributes to stochastic
field sources; other spontaneous photons belong in an outgoing-radiation ledger.
At transparency the incident coherent beam has zero stimulated gain, but total
output intensity can include added spontaneous light. Guided-noise normalization
must follow photon rates, dt, volumes and represented bandwidth, not arbitrary
noise amplitude. A unified material law plus distinct injection/extraction biases
is a proposed direction, not an implemented change. No solver code changed.


## Intensity / phase / both beam maps — 2026-12-14

User requested radio options on Inside the diode for **Intensity only**, **Phase
only**, and **Both**, for both propagation directions, with a cyclic0–2pi color
map and weak-light phase fading toward white. Implemented across current state,
strong-moment snapshots and requested movies, including the surrounding air.

Completed:

- New phase controls above the optical cards. Intensity remains the default.
  Both displays forward/backward intensity cards plus a separate phase card for
  each direction. Carrier chart and slice retain their existing purpose.
- `web/phase.js` implements a fixed cyclic color wheel (0=2pi), common legend
  at0,pi/2,pi,3pi/2,2pi, and blend-to-white weight
  `sqrt(clamp(I/(Iref*fade_threshold),0,1))`. Default threshold10%, adjustable
  0.1..100% of the shared intensity reference. Zero light is white; missing data
  is gray. Shared scales include exterior fields and fixed-scale overrides.
  Radio/fade preferences persist locally under `diodesim.phaseView.v1`, separate
  from simulation configuration/checkpoints. Mode changes do not advance/reset.
- Display is **slowly varying envelope phase arg(E±)** wrapped0–2pi. Optical
  carrier oscillations are not sampled by this grid. No frame-by-frame phase
  subtraction or reference reset: temporal/lateral relative phase is preserved.
  UI explains envelope convention, weak-light masking and unavailable phases.
- Capture candidates now copy complex64 forward/backward fields whenever the
  existing peak score improves; completed chosen fields are retained. This avoids
  per-step angle computations in ordinary runs. Added arrays `capture_fields`,
  `capture_completed_fields`, and `near_completed_fields`. Snapshot phase values
  derive from these complex fields, not intensity-only approximations.
- `nearfield.reconstruct(...,complex_fields=True)` exposes the same propagated
  fields before squaring. Snapshot/movies derive intensity AND phase from that
  single reconstruction, preserving timing, interpolation, diffraction and lens
  limits. Unavailable exterior rows have null phase as well as null intensity.
- Current snapshot includes `phases.plus/minus`; captured events also include
  `phases`, and `near_field.phases` contains exterior values. Preview selection
  matches intensity axes. Intraroundtrip updates remain scalar-only.
- Checkpoints retain phase arrays/provenance with unchanged schema3/solver4;
  current archive has30 arrays. Old intensity-only captures load without fabricated
  phase: UI directs user to Current state or another complete RT. New completed
  RT recollects phase. New/partial capture checkpoint continuation is preserved.
  Extra complex capture arrays are accounted in state-memory checks.
- Requested movie replay stores float32 phase planes in extra disk maps. Frame
  binary concatenates diode intensity/carriers, air intensity, diode phase and air
  phase. Metadata contains phase shapes/range/reference. The browser decodes all
  synchronized planes on the same frame request; no per-phase extra network request.
  Budget formula is now3*(2*ceil(50/dt)+1)*(5*nz+8*near_cells)*nx*4 bytes. All
  files close/clean with the movie; cap remains8 GB. Ordinary unrequested runs
  have no movie phase file or per-step movie atan2 work.
- Native ABI **8→9**, backend `c-fftw-cpu-9`, pointer table43 entries:41 candidate
  complex64 fields,42 optional float32 movie phases. Complex field evolution,
  material equations, RNG draw order, timings, etc. are unchanged. Rebuilt with
  `.venv/bin/python -m diodesim.build_native`. User server not restarted/touched;
  restart and Ctrl+Shift+R to load. Other computers must rebuild their backend.
- README.md, MODEL.md and HOW_TO_RUN.md updated with controls, phase convention,
  old-capture handling, binary format, resource accounting and ABI9 instructions.

Verification:

- **122 tests passed in68.22s** in full suite (`DIODESIM_THREADS=2`, with local
  socket permission for HTTP fixtures). New `tests/test_phase.py` checks known
  wavefront/global phase, peak fields/intensities/phases, checkpoint continuation,
  old intensity-only files and Python/C agreement.
- Movie tests compare every diode/exterior phase frame with original complex
  fields (circular comparison) and still verify untouched live state/RNGs.
- `node tests/phase_colors.js`: cyclic endpoints, negative-angle wrap, zero-light
  white, fade and adjustable threshold. Existing client progress checks pass.
- Isolated headless browser passed existing simulation smoke, optics and extended
  movie workflow: all three radio modes, both directions and air, synchronized
  movie phase, fade/persistence, mobile/large text, restore snapshots and Continue.
  No JS exceptions. Existing optics browser test needed a wait after reload for
  initial server state before staging; independent bench readiness does not imply
  the API state has arrived. Inspected `/tmp/diodesim-movie-browser.png` showing
  the shared legend and all four optical cards. User runs were untouched.

Outstanding / next steps:

- User review on a developed pulse train/known mode. Early noise naturally has
  irregular phase; weak-light whiteness is a visualization confidence cue.
- Absolute envelope phase has arbitrary global reference; this view does not
  reconstruct the optical carrier or introduce coherent carrier-grating physics.
  Numerical phase accuracy still requires converged sampling and nearfield traces.
- Optional later phase unwrapping, relative-wavefront fits, or lineouts can be
  considered if requested. Signed transparency population and conservative
  carrier/photon physics discussed above remain proposals, not implemented here.

## Phase curves in the diode slice — 2026-12-14

Completed user request: the “Inspect a longitudinal slice” chart now overlays
forward/backward envelope phase as dashed lines in the same teal/orange colors
as their solid intensity curves. Intensity remains normalized to the shared slice
peak on the left axis; phase has an independent fixed 0–2π right axis. This slice
always shows both quantities, independently of the beam-map radio selection.
Phase lines break at wrapped jumps greater than π and at unavailable/zero-light
samples. No unwrapping or phase reference subtraction is performed.

`opticalSlice` can select matching phase rows from the current state, selected
strong moment, or animation frame, including both exterior air regions. Missing
legacy phases remain absent. No backend, C ABI, solver physics or data-transfer
changes. Existing null intensity samples now remain gaps in the slice rather than
being coerced into zero. The chart caption describes line styles, colors and axes.

Verification: `node tests/slice_phase.js` checks diode/air row selection, missing
legacy phases, actual chart dash settings, independent scales and wrap/missing-data
breaks. Existing client progress, phase color and optics model Node checks pass;
JavaScript syntax and `git diff --check` pass. No server restart or user run was
performed. Refresh the browser to load the changed client.

Next: user review of phase lineouts on their developed pulse/mode; previous
physical calibration and conservation proposals remain outstanding.

## Experiment Setup configuration controls — 2026-12-15

Moved Download configuration, Load configuration, and Restore defaults above
the parameter cards, after the setup notices, matching the Optics Test Bed
layout. The existing control IDs and draft handlers are reused.

Verified the HTML places one copy of each control before the fields. Client
progress and optics model checks passed. No new issues identified. Refresh the
browser to see the new placement.


## Sidebar round trips and 100-round-trip calculation timing — 2026-12-16

Completed: below all existing navigation-pane information, show the live fractional
round-trip count and the wall-clock seconds used to calculate the last completed
nonoverlapping block of 100 round trips. The displayed duration stays unchanged
until another 100 complete; before the first block it says “Waiting for 100 round
trips”. The block's start/end RT numbers are displayed. Statistics remain visible
in the narrow-screen layout as well as the sticky desktop sidebar.

Worker `RoundtripTiming` accumulates `perf_counter` durations around live solver
advance calls, including scheduler delays and in-call progress servicing. It
excludes paused time, separate chart/snapshot generation, recording seeding/replay,
and checkpoint I/O outside solver calls. Pause/Continue retains partial measured
blocks. Reset/load/import resets performance history (not stored in checkpoints).
A loaded partial RT is skipped so only whole newly calculated RTs are measured.
Each advance is currently capped at an RT boundary, preserving exact 100-RT blocks.
If future work batches multiple RTs per worker call, update the timing boundary
handling accordingly. Timing does not measure end-to-end UI/diagnostic overhead.

API `roundtrip_timing` is null or a small seconds/start_roundtrip/end_roundtrip
object. Scalar progress events remain free of graphics; no extra solver arrays,
per-cell work, C changes or native rebuild. Client updates counters through the
existing progress renderer, also while viewing Optics. User server not restarted.
Restart server and hard-refresh browser to activate the changes.

Verification: 13 tests passed across `tests/test_server.py` and
`tests/test_progress_updates.py`, including both backend control-flow paths,
100-RT publication cadence, stable partial-block values and partial-load handling.
HTTP tests used isolated local sockets. `node tests/client_progress.js` verifies
sidebar counter/timing rendering and that scalar polls do not redraw plots.
JavaScript syntax and `git diff --check` pass.

Next: review timing on the user's production grid. Existing physical calibration,
carrier–photon conservation and coherent-grating proposals remain outstanding.

## Aligned carrier-population image — 2026-12-16

User requested a separate N image below the optical intensity/phase maps, with
matching dimensions/alignment, visible in frozen snapshots and animation, but
populated only inside the diode.

Existing captures already retain shared carriers per material cell alongside both
beams, and requested movies record N at every selected time step (float32 display
frames); no new recording or solver allocation is required. Updated the existing
carrier card, rather than duplicating it: “Carrier population N”, below both
optical rows, same canvas size and matching x/z coordinates. In the extended
beam view the chip occupies the center third, facets and gain/absorber boundary
align exactly, and the two air regions are blank. Legacy views without surrounding
fields retain matching chip-only coordinates. Snapshot preview sampling still
follows the optical maps; movies retain every diode-grid cell.

N uses a fixed 0–1 sequential pale-to-dark-teal scale, independent of optical
normalization/fixed-scale settings and map intensity/phase radio selection. It is
the current normalized shared population, not calibrated charge density or the
proposed signed transparency-referenced density. Frozen/current/selected moments
and animation all reuse their synchronized `maps.carriers`. No C/backend/API or
physics changes; refresh browser, no server restart or C rebuild required.

Verification: `node tests/carrier_map.js` checks exact optical/carrier image
bounds, aligned facets/material boundary, absence of exterior carrier painting,
fixed N scale and placement below phase cards. Existing slice/client progress
Node tests pass. All 7 animation tests pass, including recorded cell populations
matching original states in both backends. JS syntax and `git diff --check` pass.
User server and ongoing runs untouched.

Next: user review on a developed pulse train. Other scales such as carrier change
relative to the pre-pulse state could be considered on request; the current map
shows actual normalized N with a stable reference. Prior physical calibration
and conservative carrier–photon modeling tasks remain open.

## Calculation timing interval reduced to 20 RT — 2026-12-16

User requested changing the sidebar wall-clock measurement from 100 to **20 round
trips**. Worker now completes nonoverlapping 20-RT timing blocks; sidebar title
and waiting text match. Existing measurement scope, pause/continue retention and
reset/load behavior are unchanged. RF spectrum history remains independent.

Verified: all 5 worker progress/timing tests pass with 20-RT cases, including both
backend control paths and partial-state loading; Node client progress/timing
checks, JS syntax and `git diff --check` pass. No C changes or rebuild required.
Restart server and hard-refresh browser to activate; user server not touched.
No new open issues. Next: assess calculation timing on production runs; prior
physical modeling/calibration work remains outstanding.

## Full-round-trip local diode probe charts — 2026-12-16

User requested a new Output diagnostics card with three joined time plots, one
per adjustable lateral position (defaults 0, +80, −80 µm). Confirmed via question:
beam means **total intensity |E₊|²+|E₋|²**, not separate directional traces.

Completed:

- Three full-width plots in a single card at the top of Output diagnostics. Each
  overlays beam intensity at the chip z midpoint (solid teal, left axis), shared
  N at gain midpoint (dashed blue) and absorber midpoint (dashed orange), using a
  separate fixed 0–1 right axis. Horizontal extent is one complete RT. Titles
  show requested and actual sampled x; status reports actual beam/gain/SA z,
  absolute time window, sample count and dt. Nearest represented material cells
  are used without interpolation or stripe averaging. Narrow windows clamp the
  default ±80 requests to window edges; explicit requests outside window rejected.
- Pause → edit three x inputs → Apply probe positions → Continue for one RT.
  Applying clears only probe records, preserving fields/carriers/RNGs/delays and
  current RT. Dirty input edits survive ordinary graph refreshes until Apply.
  New run/reset uses defaults; checkpoint load restores that file's positions.
  Diagnostic positions are separate from physical Setup configuration JSON.
- New `diodesim/probes.py`: float32 ring `[nt,3,3]` storing simultaneous post-step
  total intensity/gain N/SA N at every solver dt. Full recent RT (or available
  partial record) is retained; at partial RT the ring is a rolling RT, like the
  output history. The sampled window is independent of frozen moments/movies.
  `probe_start_step` prevents presenting old/missing samples after position changes
  or old checkpoint loads. Data storage is 36 bytes/time step, <=7.2 MB at 200k
  RT sample limit, included in core state resource checks.
- Native C samples three cells after field/carrier updates with constant work per
  step, no new inner-loop callbacks or lateral reductions. Reference backend
  samples the same completed state. Physical equations and random draws unchanged.
- Snapshot `diode_probes` transports all samples up to1800; for larger windows,
  per-bin extrema of all three curves share selected chronological time indices
  (200 bins, <=1202 points/plot). Full-resolution raw diagnostic record stays in
  worker/checkpoint; plot/export snapshot values use display reduction. No probe
  arrays in intraroundtrip scalar progress events. Existing graph revision cache
  handles delivery at RT boundaries and while paused.
- POST `/api/probes` with `x_um:[x1,x2,x3]` applies positions only while paused;
  worker rejects changes during running/recording. API errors preserve old data.
- Checkpoint adds `probe_traces` plus metadata `probes:{x_um,start_step}`; current
  archive31 arrays, schema3/solver4 unchanged. Probe payload validation checks
  shape/dtype/finiteness/nonnegative intensities/N bounds and time provenance.
  Older supported files load with empty fresh probe records. Optional probe array
  is excluded when counting historical archive layouts, including synthetic old
  fixtures retaining independent newer diagnostic arrays.
- **Native ABI9→10**, backend `c-fftw-cpu-10`; pointer table45 entries:43 trace
  float32 ring,44 int64 x/z indices. Native rebuilt successfully on this computer.
  README, MODEL, HOW_TO_RUN updated. Restart server + Ctrl+Shift+R to activate;
  other computers must rebuild. User server/runs were not restarted or modified.

Verification:

- Full regression suite **130 passed in51.41s**, DIODESIM_THREADS=2, with local
  socket permission for isolated HTTP fixtures. New tests compare every recorded
  sample against simultaneous full fields/carriers, both orientations, Python/C
  and substepping; verify checkpoint resume, legacy files, invalid positions,
  unchanged physical state, correct section centers and extrema-preserving plots.
- HTTP coverage checks probe Apply/reset/collection, invalid requests preserving
  previous data, and physical state remaining at the same step.
- Node slice phase, carrier map, client progress, phase colors and optics checks
  pass. JS syntax and `git diff --check` pass.
- Isolated headless browser passed simulation smoke, optics and movie workflows
  plus new probe checks: three plots, edit retention, Apply, subsequent full RT,
  unchanged simulation step on Apply, titles and mobile/large-text layouts. No JS
  exceptions. Visually inspected `/tmp/diodesim-probes-browser.png`: three aligned
  time plots with independent carrier scales. Logs in
  `/tmp/diodesim-movie-20261210-uzqcxkdg`. No user server interaction.

Outstanding / next steps:

- User inspect plots after pulse formation; early noise may dominate intensity
  while carrier curves change only weakly. Actual N remains normalized prototype.
- Coarse x/z grids can put probes noticeably away from requested positions; actual
  coordinates are shown. Refine grid for quantitative interpretation. Optional
  interpolation/full-resolution trace export can be added if requested.
- Probe positions currently start at defaults on a new run; checkpoints, rather
  than physical configuration JSON, preserve diagnostic selections/history.
- Previous physical calibration/conservation/coherent-grating proposals remain.

## End-mirror external Fourier-screen overlays — 2026-12-16

User requested simulating a weak diagnostic transmission through either end mirror,
followed by 10 cm of free space, an f=10 cm lens, and 10 cm more propagation to a
screen. When selecting either mirror lateral profile, overlay the external screen
intensity as a dashed curve. No actual cavity transmission/loss is requested.
The later “1mcm” phrase was treated as a typo for the initially specified 10 cm.

Completed:

- Output diagnostics lateral chart: solid teal mirror intensity, dashed orange
  Fourier-screen intensity, for both Left mirror and Right mirror. Other channels
  remain single-profile. Legend describes geometry, individual peak normalization,
  RT averaging and phase sensitivity. Same physical x units (µm) at each plane;
  chart covers the union of both coordinate extents, without width rescaling.
- External ABCD P(f)L(f)P(f)=[[0,f],[-1/f,0]], f=0.1 m. Screen intensity is
  |FFT(E_mirror)|² and screen position X=λf*νx, using each mirror grid's own pitch.
  Discrete frequencies are shifted for display. The existing complex one-way
  mirror fields are used in linked geometry; legacy midpoint proxies and their
  limitations remain when that model is selected. Same scalar slow axis only.
- Intensities are accumulated at every time step then averaged over the same
  completed RT as the solid mirror curve. Do not Fourier-transform intensity or
  coherently time-average fields. Both curves normalize independently, so any
  constant weak output-coupling fraction and Fourier amplitude scale cancel.
  Phase tilt/curvature can change screen intensity while mirror intensity stays
  unchanged, but a pair of intensity profiles does not uniquely retrieve phase.
- New `mirror_screen.py` owns float64 completed/sum arrays `[2,nx]` each, physical
  axes, availability and checkpoint validation. Both backends reuse mirror spectra
  already computed for transverse moments: no extra C-loop FFT or callbacks,
  just two Nx intensity accumulations per time step. Fields, carriers, delays,
  losses and RNG draws unchanged. Additional storage32*Nx bytes, budgeted.
- `channels.left_mirror.fourier_screen` / right carry screen axis, normalized y,
  availability and geometry. Only graph snapshots carry profiles; no progress
  payload change. Canvas renderer supports dashed ordinary intensity curves.
- Checkpoint retains both arrays plus `mirror_screen_start_step`; current archive
  has33 arrays with unchanged schema3/solver4. Optional diagnostic arrays are
  subtracted when validating historical archive layouts. Old checkpoints start
  collecting fresh screen data, waiting for a complete newly calculated RT; an
  imported partial RT is not mislabeled as a full camera exposure. New first-RT
  partial profiles follow the existing mirror diagnostic convention.
- **Native ABI10→11**, backend `c-fftw-cpu-11`, pointer table47 entries:45 screen
  completed profiles,46 screen sums. Rebuilt successfully on this computer. Other
  computers must rebuild. Restart server + hard-refresh browser to activate.
  README/MODEL/HOW_TO_RUN updated. User server and runs not restarted or changed.

Verification:

- Full regression suite: **134 passed in78.28s**, DIODESIM_THREADS=2, using
  isolated local HTTP sockets.
- Four new numerical tests pass: sampled Fourier operator agrees with general
  Collins ABCD propagation and analytic Gaussian width; phase-only tilt shifts
  screen correctly; opposite phases at separate times add intensities rather than
  cancel. Both numerical backends match independently accumulated per-step mirror
  FFT intensities for linked/legacy geometry, left/right distinct mirror pitches,
  checkpoint resume and old-file collection boundary behavior.
- Existing solver/native/probe targeted suite:44 passed. Node client progress,
  slice phase, carrier map, phase colors and optics checks pass. Syntax and
  `git diff --check` pass.
- Isolated browser passed all existing simulation/optics/movie workflows and added
  mirror checks: two plotted series on left/right selection, dashed flag, geometry
  legend, normalized screen, no overlay on another channel, no JS exceptions.
  Inspected `/tmp/diodesim-mirror-screen-browser.png`. Logs:
  `/tmp/diodesim-movie-20261210-8mo9215u`.

Outstanding / next steps:

- User inspect a developed pulse train with calibrated mirror geometry. Current
  Fourier-screen resolution/extent follow Nx and mirror-plane window; finite
  sampling and ideal unlimited lens/screen apertures require convergence checks.
- This is a phase-sensitive camera diagnostic, not a phase-retrieval algorithm.
  Existing physics calibration/conservation/coherent-grating proposals remain.


## Apply six operating parameters on Continue — 2026-12-17

User requested editing six non-geometrical parameters while paused, replacing
active values on Continue without resetting the simulation. Implemented whitelist:
gain_current_a, absorber_bias_v, output_fraction, grating_gdd_ps2,
gain_recovery_ps and absorber_recovery_ps. This supersedes earlier statements
that all Setup edits require a new run.

Completed:

- Six existing Setup controls now explicitly say “Applies on Continue”. A global
  notice lists pending operating edits, or explains the permitted changes.
  Continue reads only these six controls, posts them with the RT increment to
  `/api/advance`, and explains applied changes. Other draft changes (including
  invalid structural drafts) remain for Start new run and do not enter this API
  update. Imported/reset drafts can also change these six values on Continue;
  user sees the pending list. Existing state keeps its geometry/orientation/grid,
  timing, step, fields, carriers, RNG streams, observation records and probe setup.
- `TravelingWaveSolver.update_parameters` validates the entire candidate config
  against the active structural settings, rejects all non-whitelisted updates,
  and applies changes only at RT boundaries. Validation/filter allocation occur
  before state mutation. Invalid update/increment does not advance or alter state.
  API requests omitting `updates` retain previous behavior. Continue with no changed
  operating values leaves the existing configuration/filter untouched.
- Gain current changes the pump equilibrium dynamically; N is not reset. Bias and
  recovery affect subsequent carrier/gain/absorption updates using existing model
  laws. Output fraction changes at the output interaction. Native calls rebuild
  their coefficient grids from active config, so both backends use new values.
- Grating GDD rebuilds the active left temporal FIR and invalidates its derived
  filtered cache. `DelayArm.with_kernel` preserves chronological raw stored fields
  and repartitions the pure-delay buffer/history for the new center-compensated
  impulse length. The physical/group arm delay and full RT step count remain fixed.
  Shorter impulse windows use retained history exactly. Longer windows can require
  older samples no longer retained: only this missing prefix is zero-filled; UI
  reports its count and ps span as a switching transient. Pre-simulation history
  is known zero and is not reported as lost. This is not exact reconstruction of
  unavailable old fields. If temporal filtering/delay-only mode bypasses GDD, the
  new value is stored but stays inactive; UI explicitly says so. Modes are not
  toggled, spatial operators and the right-arm delay/filter stay unchanged.
- Active configuration and checkpoint metadata now retain `parameter_changes`
  (step/time, old/new values and history padding). Snapshots/exported traces expose
  the log. Older checkpoints default to empty history. Archive layout/schema and
  native ABI11 remain unchanged. Checkpoint continuation of resized FIR caches,
  buffer indices, kernel coefficients and RNGs is deterministic in the same backend.
- README/MODEL/HOW_TO_RUN updated. Restart Python server and hard-refresh browser;
  no C rebuild needed. User server/runs were not restarted or modified.

Verification:

- Full regression suite: **142 passed in86.57s**, DIODESIM_THREADS=2, with
  isolated HTTP socket permission.
- Seven new numerical tests passed: both backends preserve all dynamic arrays,
  RNGs/indices on coefficient changes; chronological arm remapping and explicit
  missing prehistory; both signs of GDD with larger tap counts; unchanged arm/RT
  delays; Python/C trajectory agreement; exact checkpoint continuation after
  parameter changes; invalid/structural updates are atomic; bypass and mid-RT rules.
- API test covers invalid updates/increment preserving config/step/status and all
  six changes applying on the next advance. Existing progress mocks remain valid
  for API callers omitting updates.
- Isolated browser passed simulation, optics and movie workflows; added checks
  change gain current on Continue while a structural nz edit remains unapplied,
  pending notice clears after the completed RT and change history is published.
  No JS exceptions. Logs `/tmp/diodesim-movie-20261210-alagrdl1`.
- Node client progress, slice phase, carrier map, phase colors and optics tests,
  JS syntax and `git diff --check` pass.

Outstanding / next steps:

- User review on a developed pulse train. Larger-GDD history padding can produce
  a short transient; a continuously recorded longer raw prehistory would be needed
  to remove that limitation for arbitrary filter growth. No hidden full history
  allocation or simulated settling rounds were introduced.
- Existing RF/beam histories and 20-RT timing blocks continue across operating
  changes, so those windows can span multiple settings. The recorded change-step
  log supplies provenance; currently no dedicated UI history plot.
- Physical conservation/calibration and coherent-grating work remain open. These
  operating controls modify the current provisional normalized model only.

## Sidebar controls, menu order and average RT time — 2026-12-17

Completed user layout request:

- Moved the existing Start new run / Pause / Continue button group into the
  navigation pane immediately above 01 Cavity overview. Reused IDs/handlers,
  without duplicate buttons. Sidebar controls remain available in Optics view
  as well; removed the old Optics-specific rule that hid this button group.
- Moved the round-trip count/timing card immediately below the complete menu.
  Swapped and renumbered the last entries:05 Optics test bed,06 Sweeps & comparison.
  Statistics are thus below06 Sweeps, as the final item in the reordered menu.
- Completed timing shows “<20-RT seconds> s · <seconds/20> s / RT average”. Both
  values derive from the same completed20-RT block and retain existing update
  cadence. No extra live calculation or backend/API changes.
- Desktop buttons stack at full sidebar width. Narrow screens use a wrapping
  grid, including larger-text preference. Existing sticky independently scrollable
  desktop sidebar and narrow-screen visible statistics remain.

Verification: Node client progress/timing test checks12.5 s →0.625 s/RT and still
verifies scalar progress does not redraw graphs. Isolated browser simulation,
Optics and movie workflows all passed with no JS exceptions; added checks verify
button/menu/statistics DOM order, unique controls and reordered links, and updated
Optics test verifies persistent controls. Existing narrow/large-text checks pass.
Inspected `/tmp/diodesim-mirror-screen-browser.png` showing the new sidebar.
Logs `/tmp/diodesim-movie-20261210-xydod4z_`. JS syntax and `git diff --check` pass.

Client-only change: Ctrl+Shift+R to activate, no server restart or C rebuild.
User server/runs untouched. No new outstanding issues. Next: user review of layout;
previous physical-model calibration and GDD prehistory limitations remain.

## Requested deterministic single-pulse test bench — 2026-12-17 (clarification pending)

New user request, not implemented yet: add a separate navigation page to define
one test pulse, advance an exact selectable number of solver time steps repeatedly,
and compare immutable initial vs current pulse, including energies and temporal
lineouts at arbitrary selectable x. Allow display-only temporal alignment without
independent amplitude normalization. Show current gain/absorber carriers; provide
independent gain/absorber enable controls. Start from diode equilibrium. Pulse
controls requested: Gaussian temporal width in ps, horizontal width in µm at the
diode, horizontal TEM/Hermite–Gaussian orders0–3, longitudinal center, pulse energy
in pJ. Multiple/colliding pulses are explicitly later scope.

Reviewed existing solver/arm-delay, worker, server, carrier initialization and movie
paths. Proposed independent test solver/worker and configuration snapshot copied
from the active cavity, preserving the main simulation. Proposed noise off for
deterministic tests, immutable initial field reference, display-only x/time-shift
controls, shared intensity scale, and incremental finest-dt stepping.

Three clarification questions have been sent via async input; answers not yet
received. Do not treat proposed defaults as confirmed:

1. Energy units: current solver fields/saturations are normalized, not physically
   calibrated, and carrier/photon conservation is not enforced. Ask normalized
   energy first versus explicit user-supplied field-to-energy conversion for
   provisional pJ labels. A conversion scale alone does NOT calibrate nonlinear
   response or repair conservation. Do not silently label normalized energy pJ.
2. Pulse definitions: propose intensity temporal FWHM, lateral Gaussian-envelope
   1/e² intensity radius at the diode entrance, horizontal Hermite–Gaussian0–3.
   Ask whether initial pulse should come from the left with selectable facet
   arrival time, versus either direction and arbitrary position in the cavity.
3. Baseline/toggles: propose pumped no-light steady-state gain N and unbleached
   absorber N (existing initialization), not thermal equilibrium or optical
   transparency. Disabled material sections would lose stimulated gain/absorption
   and associated phase, retaining diffraction/delay/passive loss. Ask whether
   user instead wants passive losses disabled for a lossless propagation test.

Important implementation questions after answers: energy accounting for material
planes/substep histories vs external pure-delay/FIR storage (derived caches/history
must not be double-counted); consistent initialization of a pulse in arm buffers
with lumped ABCD/dispersion, requested spatial reference, partial temporal windows;
carrier action switches must affect BOTH field interaction and stimulated carrier
rates. Merely setting gain/absorption coefficients to zero while leaving carrier
saturation active is not a physical bypass. Existing normalized-model limitations
must remain explicit in this physics-verification tool.

No application implementation changes or tests in this discussion turn. Main
server/runs untouched. Next: obtain the three answers, then implement the isolated
bench and verify Gaussian/HG normalization, deterministic step continuation,
energy/shape comparisons, toggles, state isolation and browser workflow.

## Independent single-pulse test bench implemented — 2026-12-17

Clarifications received, superseding the preceding pending entry:

- Include explicit conversion scale for provisional pJ values.
- Allow initial position anywhere in either arm or diode and either direction.
- Permit passive losses off as well as material gain/absorber off for lossless tests.

Completed:

- New menu07 Single-pulse test bench, independent lazy numerical worker, using
  a copy of the active main cavity config (not its fields or uncommitted draft).
  Main run/sidebar controls remain separate. Creating/resetting or stepping a
  test never mutates main fields, time, parameters, carriers, RNGs or saved runs.
- Definition: temporal intensity FWHM ps, Gaussian-envelope1/e² intensity radius
  µm, horizontal HG0–3 (TEM00/10/20/30), pulse pJ and explicit scale in
  W/(µm·a.u.), z from left facet in mm and rightward/leftward branch. Negative z
  is left arm; z>chip length is right arm. Mirror/delay-derived position bounds.
  Duration spans>=2dt and<=T/8; warns below8 samples/FWHM, wide/truncated modes,
  inaccurate finite-window input-mode fit and section-grid z placement limits.
- Bias-equilibrium initial N uses the existing pumped dark gain / unbleached
  absorber initialization. Noise disabled. Default gain, absorber and passive
  switches all off. Enable gain only, absorber only, both, or passive separately.
  Switches/pulse definition apply on Create/reset, not midway through a test.
- Production solver now accepts optional test_options (gain_enabled,
  absorber_enabled,passive_losses_enabled), default all true. Disabled sections
  zero BOTH stimulated carrier terms and optical gain/absorption/associated phase;
  electrical pump/recovery remains. Passive off removes mirror, output extraction,
  internal/out-of-stripe and edge losses, plus temporal Gaussian attenuation.
  Spatial diffraction/ABCD and grating GDD remain. Test switches checkpoint as
  optional metadata; old files load with normal full interaction. No new arrays
  or schema change in ordinary checkpoints. Test page itself is temporary and
  has no portable test-checkpoint UI in this version.
- Beam initialization fills the existing complex fields, section histories and
  arm rings. HG mode includes alternating phase lobes, with free diffraction from
  the appropriate material entry. Raw arm fields are least-squares preimages of
  the configured spatial map to the requested incoming HG; finite-window residuals
  >1% warn. Filter overlap is seeded from continuation of that pulse envelope.
  Arms remain facet-referred lumped maps; no local field between lenses is claimed.
- Unique numerical state has exactly Nt residence cells: each material direction
  contributes(nz−1)*K+1, each arm pure-delay length+half FIR compensation (including
  its K−1 entry compensation). Latest material duplicates, unused terminal history,
  older FIR overlap and look-ahead cache are not additional beam energy.
  Initialize once to requested pJ via scale*sum(|E|²)*dx*dt. Result is labeled a
  numerical stored-field estimate, not calibrated EM energy including dispersive
  filter storage. Gain model still lacks carrier/photon conservation. No evolved
  renormalization hides finite-filter/projection errors. Zero-GDD identity/unitary
  cases conserve the estimate to roundoff, including K1/2/4.
- Immutable original intensity is float64 temporary disk mmap[Nt,Nx], removed on
  replacement/shutdown; storage8*Nt*Nx bytes. Current data read from unique solver
  storage. Full initial/current pJ and ratio, current step/dt/elapsed time, mean
  section populations, full-resolution current diode N map and section boundary.
- Advance N exact finest-dt steps repeatedly, one RT, or Pause test (safe256-step
  batches, not necessarily RT boundary). Reaching a target pauses automatically.
  Progress carries scalars, final snapshots only publish when stopped/inspected.
- Choose arbitrary x (actual nearest represented x shown); readonly lineout/shift
  queries do not advance. Shared W/µm vertical scale, initial solid/current dashed,
  no independent normalization. Manual shift/align-peak shortest circular shift.
  20/100/500ps zoom around initial center (wraps cavity seam) or full unfolded RT;
  segments are +z diode,right arm,−z diode,left arm. Fine samples preserved in zoom;
  long chart transport retains extrema without changing stored full-time fields.
  Small chart ordinate ticks now retain sufficient decimal precision for physical
  power-density values (avoids multiple nonzero ticks rounding to zero).
- New files `beam_test.py`, `web/beam-test.js`, `tests/test_beam_test.py`.
  API GET /api/test/state?since_snapshot=..., POST /api/test/initialize,
  /advance,/pause,/lineout. Lazy worker serviced independently; application shutdown
  closes it before its parent-owned temporary directory. Invalid initialization
  leaves an existing test intact. Active test rejects edits except pause/inspect.
- **Native ABI12**, c-fftw-cpu-12; added scalar lossless flag to State for mirror
  losses; wrapper supplies appropriate carrier/gain/phase grids and output fraction.
  C library rebuilt on this computer. Main defaults preserve existing behavior.
  README/MODEL/HOW_TO_RUN describe workflow, conventions and numerical limits.
  Restart server + Ctrl+Shift+R to activate; other computers must rebuild native.

Verification:

- Full suite: **163 passed in62.17s**, DIODESIM_THREADS=2, with isolated HTTP sockets.
  Includes20 new numerical test cases plus HTTP workflow, previous features and
  default production backends. After final carrier-display precision refinement,
  all20 test-bench numerical cases passed again in1.99s.
- Tests cover requested initial pJ; shared unchanged scales; mode orders0–3,
  inside/left/right placement; both directions and K1/2/4; exact storage sample
  count; lossless one-RT conservation; gain depletion/energy increase and absorber
  bleaching/energy loss; independent incremental stepping; readonly x/shift;
  reference immutability; invalid spec preservation; zero-GDD full-arm unitary
  behavior; Python/C agreement; test-switch checkpoint replay.
- HTTP verifies main snapshot unchanged throughout creation, multiple advances,
  x/shift queries, invalid replacement and pause during long test; unchanged
  revision omits snapshots. Browser exercises Create→Advance→change x→Align→Advance,
  energy ratio, main step isolation, three viewport widths/large text, and physical
  axis labels. Existing main/optics/movie workflows all pass, no JS exceptions.
  Final logs `/tmp/diodesim-movie-20261210-_zr4ynl8`; screenshot inspected at
  `/tmp/diodesim-beam-test-browser.png` (earlier logs5gkjs53k also pass).
- Node progress, slice phase, carrier map and JS syntax checks pass. Diff whitespace
  check passes for implementation files. User's NOTES_TO_MYSELF.md has an unrelated
  pre-existing trailing space; it was excluded from that check and not modified.

Outstanding / suggested next steps:

- User inspect first the default lossless delay-only/zero-GDD reference, then gain
  and absorber separately, then full optics/dispersion with grid convergence.
- Numerical stored-field energy is deliberately not claimed to include exact
  dispersive-filter energy or cure uncalibrated carrier/photon rates. The supplied
  conversion makes pJ labels explicit, not experimentally calibrated physics.
- Finite-window HG preimage may be poorly represented for some optical maps;
  warnings report residual. Arm field coordinates and z placement limitations
  should be respected in comparisons. No explicit lab-plane reconstruction added.
- Initial/canonical diagnostics can add significant memory/work for the largest
  grids and temporary disk for the original map. Profile if this on-demand tool
  becomes a bottleneck; no extra allocation in normal main simulations.
- Multi-pulse/collision initialization and portable test-run save/resume UI remain
  future scope. Existing carrier conservation/calibration/coherent-grating work
  remains open.

## Absorber bypass investigation and active-switch visibility — 2026-12-17

User reports absorber appears active with its test-bench checkbox unchecked.
Reviewed browser initialize payload, isolated worker, Python material update and
native coefficient grids/C update. Both backends correctly disable stimulated
carrier bleaching, absorption and associated phase when absorber_enabled=false.
Reproduced with nz120, temporal_substeps5, 10ps pulse centered at z4.75mm,
0.001pJ, other interactions off, 120 steps: disabled energy ratio1 to roundoff,
absorber N exactly unchanged; enabled ratio0.77397596335 and positive bleaching.
No numerical absorber bypass defect was found. Existing checkbox edits apply only
on Create/reset; changing a checkbox after creation does not alter the active test.
Asked user whether switch was unchecked before/after creation and which observable
suggested absorption; answer still pending at time of implementation.

Added a visible active-test interaction summary beside stepping controls, sourced
from snapshot.test_options rather than checkbox drafts. Each switch reports ON/OFF.
If checkboxes differ, a warning explicitly says Create/reset is required and that
Advance retains active settings. Changes update the warning immediately. Kept
existing initialization-only switch semantics and all main-run behavior unchanged.
Client-only change; hard-refresh browser, no server restart/C rebuild required.

Verification: test-bench numerical suite24 passed, including four new Python/C
fine-grid absorber on/off regression cases. New Node control test checks that an
unchecked draft does not falsely report an active absorber as disabled, warning
clears on agreement, and display does not mutate solver options. JS syntax passes.
No user server or runs touched.

Outstanding: if user reproduces absorption after Create/reset with active summary
showing Absorber OFF, investigate their configuration and whether passive losses,
finite spatial projection, temporal filtering or lineout redistribution explain
it. Carrier/calibration and dispersive stored-energy limitations remain unchanged.

## Actual optics reproduced apparent absorber loss; arm seed fixed — 2026-12-17

User confirmed apparent absorption even after unchecking and Create/reset.
Read ONLY their live GET /api/test/state at localhost8765 (approved curl); did not
reset, advance or restart their worker/server. First state had both interactions
ON at step480. After user explicitly reset, state correctly had gain/absorber/
passive all OFF at step0. Thus checkbox payload/worker options were correct.

Reproduced independently using their actual config: absorber_left, nx64,nz120,
K5, both350mm arms; spherical9mm at9.244mm and cylindrical75mm at93.25mm,
full arm optics, temporal filtering/GDD2ps², pulse10ps/60µm/1pJ atz−5mm rightward.
With all interactions off, old code left energy ratio0.0988687103 after480steps,
while absorber N remained EXACTLY zero. Earlier delay-only tests missed this.
With absorber/gain on ratio0.2174300242 matched the initial live result exactly.

Root cause was test initialization's least-squares inverse of the finite sampled
arm spatial operator. Near-identity optics still has near-null spatial edge modes:
smallest singular value~2.6e−15. Inverting down to rcond1e−10 amplified input
energy by10.1148 despite a tiny entrance fit residual. Initial energy normalized
this nonphysical preimage; the map then discarded the extra components upon entry,
creating a huge apparent absorption even with material and passive losses off.

Fixed BeamTest.arm_mode: seed via spatial map ADJOINT (equal-pitch facet grids),
physical backward propagation and inverse for a fully represented unitary map.
Do not invert finite-window attenuation or amplify near-null components. Preserve
one-time requested-energy normalization, exact evolving scale and ordinary solver
physics. Existing entrance residual warning retained/rewritten for backward seed;
finite-window entrance mismatch remains possible and is explicitly reported.
README updated. This supersedes earlier statements describing arm least-squares
preimages and the earlier conclusion that only stale checkbox state was implicated.

With exact user config, new all-off energy ratio after480steps0.99999891247,
absorber N0. No evolved renormalization. Tiny remaining error is finite optical/
FIR numerics, not active absorber. User told diagnosis and numerical before/after.

Verification:28 test-bench numerical cases pass, including four new actual-optics
regressions (Python/C × temporal filter off/on), >99.9998% retention and unchanged
absorber N. Existing enabled absorption, energy, HG, checkpoint and lossless tests
pass. Node active-switch test and implementation whitespace checks pass.

Requires server restart (worker imports Python initialization) and Create/reset
of the test pulse. No C rebuild; existing test arrays cannot be corrected by
Continue. User server/runs intentionally untouched. No automatic tests on live API.

Next: user retry same all-off case, then absorber and gain separately. Prior
physical calibration/carrier-photon conservation and finite window/FIR energy
limitations remain. No changes to main simulation optics or material equations.

## Center-intensity rise with interactions off explained — 2026-12-17

User observes ~10% higher x0 pulse in all-off test. Read live state readonly:
step250, all three switches false, 10ps/60µm/1pJ atz−5mm rightward, same lens
geometry as preceding investigation. Nearest requested x0 is−3.515625µm (evenNx64).
Displayed peak ratio1.131645796 and full stored-energy ratio0.9997804044.
Independently reproduced exact values. This is transverse reshaping by the active
arm map, not material gain: initial raw arm profile has second-moment-equivalent
1/e² radius68.11934µm; peak after entry60.01021µm. Width decrease predicts center
intensity increase. Transversely integrated temporal-peak ratio0.998466 (GDD active).
With GDD0, center ratio1.1333843, integrated peak~1 and total energy~1 (1e−11).
With arm_mode delay_only, center ratio0.9998322, integrated peak1, energy1.
Thus spatial optics alone accounts for rise; GDD contributes small temporal change.

No code/physics changes: all-off deliberately retains diffraction/ABCD/GDD.
Bench arm rows are raw facet-referred pre-map fields, not locally reconstructed
fields at physical z in the arm. The requested lateral width is at diode entry;
initial pulse in arm can have different width. Display shift aligns only time,
not optical reference plane/spatial width. Comparing x0 peaks across that map
therefore does not imply amplification. Actual field amplitude is complex E;
plotted quantity is intensity|E|² (13.16% I rise ~6.38% |E| rise).
Next if requested: add cross-x integrated temporal power trace/reference-plane
comparison to make this distinction visible. Current finite FIR energy diagnostic
and calibration limitations remain. No live simulation mutated or restarted.

## Test Create/reset reads current Setup and Optics — 2026-12-20

User requested no Start new run prerequisite for configuring a test pulse.
Implemented browser Create/reset configuration construction from CURRENT editors,
replacing the old state.snapshot.config source. Neither Start new run nor Stage
geometry is needed, including when lens/mirror edits have not been staged.

- Shared configurationWithOptics helper also backs existing explicit staging,
  keeping its behavior intact. For tests, current Setup numerical fields supply
  grid, material parameters, section length ratio and other non-optical values.
  Current Optics supplies mirror/lens geometry, wavelength, group index, chip total
  length (Setup gain/absorber ratio preserved), stripe width and keep-temporal
  checkbox; lateral window grows if required as with staging. Setup arm_mode
  is preserved so explicit delay-only comparisons remain possible.
- Optics model validates current editor contents; server already validates the
  combined Configuration and atomically replaces only a valid test. Invalid editor
  settings leave the previous test intact. Each creation resets its fields/carriers
  and initial reference using the new configuration. Subsequent Advance keeps
  that test's configuration until next creation.
- Main numerical state/configuration/progress are not reset or advanced: only the
  independent test configuration is rebuilt. No new main-run allocations/actions.
- Removed active-cavity requirement from Create handler; a main snapshot is not
  required. Updated button, nearby explanation, README and HOW_TO_RUN with editor
  precedence and workflow. This supersedes prior active-configuration copy rules.

Verification: Node test_configuration_editors checks current Setup nz/K, fresh
unstaged mirror edits across creations, optical length/section ratio, preserved
arm bypass, temporal checkbox, invalid geometry rejection and no draft mutation.
Extended beam_test_controls executes actual Create handler without any main state,
checks editor config and absorber flag sent and no main reset/advance API calls.
Both pass; optics model and main progress regression checks pass. Changed JS syntax
and implementation whitespace checks pass. No numerical equations or backend
changes; existing server's initialization validation/atomicity is reused.

Activation: hard-refresh browser (Ctrl+Shift+R); no server restart/C rebuild.
No user server/runs touched. Suggested next: user change nz/K and a lens/mirror,
then Create/reset directly and inspect resulting dt/steps per RT. Existing
calibration, energy accounting, finite-window and physical-model limits remain.

## Single-pulse test-bench parameter sweeps — 2026-12-20

User requested sweeps in the single-pulse page: same pulse definition, parameter
start/end/step, fixed advancement per value, final pulse energy versus parameter.
Implemented exact time-step targets for the first version. Distance input deferred:
physical path length and vacuum-equivalent distance differ because diode/air have
different group velocities. No new clarification needed for the requested step mode.

Completed:

- New section4 in07 Single-pulse test bench: parameter selector, start/end/positive
  increment, exact finest time steps per pulse, Start/Stop, live completed-point
  energy chart with markers (including one-point scans), result table and JSON
  export. Current pulse definition/switches and current Setup+Optics are captured
  once on Start sweep; no individual Create/reset or main Start new run needed.
- Parameters reuse the main sweep whitelist/range validation: gain current,
  absorber bias, GDD, output fraction; nominal collision coordinate is rejected
  for Optics-linked configurations and shown disabled in this geometry-based UI.
  Same limits: up to50 values, end included only when reached by positive step.
  1–20million exact fine steps per point. No replicates or random startup; each
  value begins with a fresh defined pulse, requested energy, dark biased carriers,
  and noise off. Values never continue one another. Switches/filter must enable
  the swept effect, and steps must reach it; UI explains possible flat scans.
- New beam_sweep.py PulseSweep + lazy separate worker. Keeps one sweep pulse at a
  time, releases temporary original-map/solver state between points, processes256
  fine-step batches and checks commands between batches. Ordinary individual test
  and main run are untouched. Existing Sweep & comparison worker is unchanged.
- Per-point results retain value, status, final numerical stored-field energy pJ,
  initial energy, ratio, exact steps, dt, elapsed ps, runtime and initialization
  warnings. Captured config/pulse/values live in the sweep plan. Failed points
  retain an error and later points continue. Final widths/chirp can later extend
  records without changing the sweep execution. No per-point fields/checkpoints.
- Progress publishes small result/status payloads at completed points or once/sec;
  no graphs/snapshots are calculated per fine step. UI polls sweep alongside test
  state. Stop retains completed results and discards current unfinished point.
  Results are temporary until export/replacement/server shutdown.
- GET/POST /api/test/sweep, POST /api/test/sweep/stop. Validation reuses main
  sweep_plan and validates steps/pulse object; first pulse constructed before
  replacing old sweep. Invalid starts preserve old results. Shutdown closes the
  sweep worker before removing its parent temporary directory.
- Existing main chart helper accepts optional point markers used by new sweep;
  normal charts unchanged. HOW_TO_RUN and README updated with controls, limits,
  independent initialization, relevant switches and numerical energy caveats.

Verification so far:

-14 new numerical/validation cases pass: Python/C per-point agreement with
  individual tests, exact non-batch-multiple steps, fresh energy/carriers, bias
  dependence, flat disabled-absorber curve, Stop/cleanup and failure continuation.
- Combined pulse suite before final failure-continuation case:41 passed (28
  individual test cases +13 sweep cases). Two isolated HTTP cases passed, including
  prior bench workflow and new sweep: results/steps, invalid-start preservation,
  Stop, main snapshot and individual test snapshot exactly unchanged.
- Isolated headless browser passed existing main/optics/movie workflows plus new
  sweep Start→3 finished points, exact17steps, result rows/export and unchanged
  single-test/main steps; mobile/+30% checks pass; no JS exceptions. Logs
  /tmp/diodesim-movie-20261210-don2f3yr.
- Node client control test verifies current editor config, pulse switches and step
  target sent for sweeps without main reset; editor configuration and main progress
  tests pass. Changed JS syntax and implementation whitespace checks pass.

Activation: restart Python server, then hard-refresh browser. No C rebuild. User
server/runs untouched. Full regression run underway; final result recorded below.
Outstanding: user inspect first absorber-bias/gain-current scan with interaction
ON and enough propagation time. Distance input, widths/chirp metrics and sweep
resume/portable field states are later enhancements. Existing physical calibration,
carrier-photon conservation, finite spatial/FIR energy caveats remain.

Full regression result: **185 passed in65.89s**, DIODESIM_THREADS=2, isolated local
socket permission. The final added point-failure continuation case was also
included in the subsequent14-case sweep-only pass. No unresolved test failures.

## Initial pulse energy as single-pulse sweep parameter — 2026-12-20

User requested an input-energy scan at constant gain current. Added
“Initial pulse energy (pJ)” to the single-pulse sweep selector and plot-axis labels.
API/plan key initial_energy_pj is distinct from Configuration fields; PulseSweep
copies the pulse specification and overrides its energy_pj per point. Config,
current, spatial/temporal pulse shape and all switches stay fixed. Existing range
rules (positive step,<=50values) apply; each value validated against BeamTest energy
bounds1e−15..1e12pJ before starting. This parameter is allowed only by
pulse_sweep_plan; main noise-startup sweep whitelist remains unchanged.

Chart remains final energy versus swept value; for this parameter x is initial
energy pJ. Existing table/export initial_energy_pj and energy_ratio now use each
point's actual requested energy; ratio is E_out/E_in for gain comparisons. UI hint,
README and HOW_TO_RUN explain range overrides pulse energy field and current stays
fixed. Fresh pulse and carrier initialization at each value remains unchanged.

Verification:50 targeted numerical/validation tests passed (individual pulse and
sweep suites), including Python/C × gain on/off initial-energy scans matching
individual tests, fixed4A current, correct per-point initial energy/ratio, immutable
base pulse, invalid energy ranges and rejection in main sweep. Two API/validation
checks passed on isolated sockets; API verifies1/2/3pJ scan overrides99pJ base,
unit gain lossless and unchanged single test/main snapshots. Node controls test
checks new parameter submitted with current editor config. JS syntax/diff checks
pass. No changes to numerical equations/native code; no live server/run mutated.

Activation: restart Python server and hard-refresh browser; no C rebuild.
Next: user run initial-energy scan with gain enabled and enough time steps to
traverse desired gain length. Physical pJ calibration and carrier–photon energy
conservation limitations still apply; no calibration claim added.

## Overlay final pulse shapes for single-pulse sweeps — 2026-12-20

User requested another sweep chart showing pulse shapes from all runs together,
with distinct colors. Added “Final pulse shapes · all completed runs” below the
energy chart. Each successful point contributes its FINAL temporal intensity
lineout; deterministic distinct HSL colors match a wrapping legend labeled with
parameter/value. Peak-centered time coordinates align each final maximum at0ps.
Common W/µm intensity scale; no per-run normalization, so input-energy and gain
amplitude differences remain visible. Failed/unfinished points have no curve.

- New controls Pulse overlay x (default0µm) and time window(default100ps), captured
  at Start sweep. Server validates finite x within configured lateral window and
  strictly positive finite time window; actual nearest represented x is reported.
  These independent capture controls work without creating an individual test.
- beam_sweep.final_observation computes total energy from ALL residence cells and
  final lineout together in one read-only pass. Window follows strongest final
  pulse and wraps the cavity seam. Long windows preserve extrema, endpoints and
  exact peak, bounded by2000samples; fine samples are retained for shorter windows.
  Display reduction/window does not change simulation or total energy.
- Per-point profile stores x/y, requested/actual x, absolute unfolded peak time,
  actual window and original window sample count. Captured x/window live in plan.
  Profiles are retained after solver cleanup/Stop and included in existing JSON
  export. No full per-point fields retained; changing x/window after sweep cannot
  reconstruct old runs. Existing sweeps need rerunning to acquire profiles.
- Client plots completed profiles as they arrive, including sweep without an
  individual snapshot; responsive wrapping color legend and shared chart axes.
  README/HOW_TO_RUN updated. Numerical equations/native code unchanged.

Verification:57 numerical/validation cases pass (single pulse+sweep), including
new profile/full-field agreement, exact peak and amplitude, seam-centered sorted
axis, bounded extrema-preserving reduction, read-only extraction, invalid capture
controls and1:2:3 amplitude scaling for energy scans. Isolated HTTP sweep case
passes with exported profile structure and scaling. Node controls verifies capture
x/window posted; changed JS syntax and whitespace checks pass.

Isolated browser main/optics/movie/new sweep workflows pass with no JS errors;
3 actual curves/profiles and3distinct legend colors, unchanged individual/main
steps, mobile/+30% layout. Inspected /tmp/diodesim-sweep-profiles-browser.png:
3/4.5/6pJ curves are correctly aligned and scaled red/green/purple, legend and
energy table visible. Logs /tmp/diodesim-movie-20261210-xpnj4n52.

Activation: restart server and hard-refresh; no C rebuild. User server/runs were
not restarted or mutated. Next: user inspect gain-saturation sweep. Width/chirp
metrics and arbitrary post-run x resampling remain future scope; calibration and
finite spatial/FIR energy limitations remain unchanged.

## Absorber leading-edge bleaching explanation/check — 2026-12-20

User asks whether current absorber equations actually remove leading pulse edge
and transmit later parts more strongly, since effect is not obvious in test bench.
Reviewed Python _advance_python and native coefficient mapping/diode_row: yes,
shared I=|E+|²+|E−|², dN/dt=I/Sa*(1−N)−N/taua; N0=0, N1 transparent, material
g=−q0*(1−Nmid), field exp(g*dz/2) with alpha phase. Frozen-I analytic update,
Ninf=(I/Sa)/(1/taua+I/Sa), exponential relaxation, mean old/new population for g.
This is history-dependent bleaching, not just instantaneous intensity loss.
Default b=V/4.8, q0=1.2*b/mm, taua=20/b²ps, Sa=2 normalized-intensity*ps.
Recovery can restore absorption in the weak late tail; pronounced asymmetric
leading-edge loss requires enough fluence and recovery not much faster than pulse.

Independent numerical check (no live runs touched): nx64,nz120,K5, delay-only,
absorber_left, alpha_absorber0, 10psFWHM/60µm radius, initialz−5mm rightward,
scale1W/(µm·a.u.), absorber ON, gain/passive OFF. Advanced1000fine steps in10step
batches to observe peakN. Requested pJ → finalE/initialE, max observed absorberN:
1→0.549264,0.004194;100→0.592312,0.332332;
300→0.667153,0.664351;1000→0.807218,0.913268.
At1pJ essentially linear absorption exp(−1.2*0.5)=0.548812; bleaching too small
for strong pulse asymmetry. At higher input numerical energies substantial
bleaching is present. These are chosen numerical-test settings, not measured lab
saturation energies; field-to-pJ/saturation/carrier-photon calibration remains open.

No code changes. Suggested demonstration: absorber-only with passive/gain off,
delay-only arms to remove optical reshaping/dispersion, 4.8V, 10ps/60µm, energy
scan1..1000pJ at scale1, inspect during passage; slower recovery can expose memory.
Frozen unfolded-position plots are not detector arrival-time traces, so leading
edge may be on the opposite visual side. Existing peak alignment can hide timing
shifts but does not normalize shapes. Next if needed: fixed-plane temporal
transmission trace for directly comparing leading/trailing arrival-time loss.

## Sweep overlays of gain/absorber center carrier histories — 2026-12-20

User clarified actual cavity has two pulses meeting roughly in absorber, and
requested two additional test-bench multi-run charts: absorber N(t) at absorber
z center and gain N(t) at gain z center, both at selected x, matching pulse overlays.
Implemented in single-pulse sweep section. This request did not authorize adding
a two-pulse initializer; the test still starts one pulse, explicitly noted in UI.

- New CarrierHistory uses existing native/Python probe recording (no C/ABI changes).
  For each fresh sweep pulse, set first probe x to nearest profile_x_um, reuse
  existing section-center z indices (correct for both orientations). Initial N
  recorded at t0; every completed fine step consumed from float32 probe ring.
  Sweep batch bounded by ring length to avoid losing samples before consumption.
- Stream time bins over the known requested step count (<=400bins); retain each
  channel's minima/maxima and their actual sample times, initial/final points.
  Memory is O(400), not proportional to step count/round trips; exported curves
  <=802points/channel preserve extrema from every recorded fine-step sample,
  including recovery across multiple RTs. No per-fine-step Python solver calls.
- Each result carrier_history includes gain/absorber x/y curves, actual z centers,
  requested/actual x, dt and total fine-step sample count including initial state.
  Color matches each result's final pulse profile/legend. Fixed N0–1 axes and
  common elapsed-time origin t0, with no peak alignment. Histories cover full
  advancement regardless of pulse profile display window. Caption reports exact
  represented positions. Existing sweep JSON includes histories automatically.
- Prior completed sweeps need rerunning. No main simulation/individual test changes.
  README/HOW_TO_RUN updated with time-axis and sampling semantics.

Verification:34 sweep numerical/validation tests pass, including four new backend
×orientation tests comparing every recorded point to independent one-fine-step
carrier samples at selected x (exact float32 agreement), correct sample count/time
and z. Streaming synthetic5000step/13slot ring wrap test checks extrema, bounded
output, endpoints and exact sampled values. Existing energy/profile/sweep tests
remain passing. Isolated API sweep test checks histories start0 and end at exact
elapsed ps with steps+1samples. Node controls, JS syntax and whitespace checks pass.

Isolated headless browser main/optics/movie/sweep workflows pass, no JS exceptions;
history records and caption checked, narrow/+30% overflow checks pass. Screenshot
/tmp/diodesim-sweep-carriers-browser.png inspected: two correctly labeled N charts,
shared colors, time and N axes, matching pulse legend; all-off demo curves overlap
as expected. Logs /tmp/diodesim-movie-20261210-fotimqsb.

Activation: restart Python server and hard-refresh, then rerun sweep. No C rebuild.
Live server/runs untouched. Next: absorber-only energy sweep to see bleaching and
recovery; multi-pulse initialization remains separate future work. Physical N/pJ
calibration and energy-conservation limitations remain unchanged.

Additional user-provided rough experimental energy budget (preceding discussion):
OC extracts~90%, measured pulse~300pJ (measurement plane not yet established).
If at OC, incident~333pJ and remaining~33pJ. Two gain+two absorber passages between
extractions require G1*G2*Ta1*Ta2*Tother≈10. User guesses per gain×10, per absorber÷3,
giving11.11 before other losses; consistent with Tother≈0.9. Equal passes/no other
losses instead require gain≈9.49 for Ta=1/3. Actual passes may differ in energy,
saturation and collision history; these constrain operating products, not calibrated
unsaturated coefficients. No numerical parameters were changed from these estimates.

## Shared Setup scale and physical-conversion output units — 2026-12-20

After discussing unit conventions, user authorized moving test pulse power-density
scale into Setup(default1) and converting cavity overview/output diagnostics.
Implemented Configuration.power_density_scale in W/(µm·a.u.), finite positive
1e−15..1e15. Added one editable material Setup control, removed test-specific input.
Each new test/sweep reads the captured Setup config; test page reports active scale.
Legacy pulse API power_scale is still accepted and promoted into effective test
Configuration for backward compatibility. New UI no longer sends that override.

Conversion: vertically integrated lateral density=C|E|² W/µm; output power=
C*dx_um*sum_x|Eout|² W; energy_pJ=dt_ps*sum_t P_W. No vertical height factor and no
second output-coupler extraction factor. Source is already extracted output.

Completed:
- Snapshots add units metadata, power namespace with physical train/strongest pulse/
  compressed pulse curves in W and RT energy history in pJ. Metrics add
  output_energy_pj, peak_power_w, average_output_power_w. Full-resolution samples
  determine metrics before any chart reduction. Compression curves share absolute
  power scale, rather than normalizing peaks independently.
- Existing raw train, normalized pulse/compressed and *_au metrics remain exported
  for backward-compatible consumers/saved normalized pulse comparisons. Normalized
  spectra/RF/AC/lateral profiles and inside-diode maps/phase conventions unchanged.
- Main overview temporal/energy charts and output compression use new physical
  payloads. Metric explicitly labeled Output energy / round trip, pJ, all output
  pulses combined. Two300pJ pulses mean600pJ/RT. Main sweep energy chart/table uses
  pJ, with old saved records converted using config scale(default1). Local time
  probe beam traces use W/µm; gain/absorber N retain fixed0–1 right axes.
- Scale persists through config/checkpoint using existing serialization. Old files
  missing the field default1. No native arrays/ABI/schema changes. Ordinary
  propagation/carriers/RNG remain exactly unchanged by readout scale. For fixed-pJ
  NEW test initialization, normalized amplitude intentionally depends on C.
- Main scale applies through Start new run, not the six-parameter Continue update.
  New test creation/sweep reads current Setup directly. Changing C later changes
  physical interpretation of tuned normalized saturation scales; keep it fixed.
- README/MODEL/HOW_TO_RUN document equations, reference planes, multiple-pulse RT
  energy, shared scale and calibration limitations. Updated sidebar wording.

Verification so far:
-72 targeted numerical cases pass (new10 power-unit tests +28 individual pulse+
  34 sweep). Includes exact600pJ two-pulse output, dx once, no double extraction,
  power/mean-power/RT-history values, equal physical compression at GDD0, validation,
  Setup-driven fixed-pJ initialization, old-config default and checkpoint scale.
  Both Python/C prove different C leaves fields/carriers/output arrays/RNG identical,
  while physical readouts scale proportionally.
- Node controls/editor/progress tests, JS syntax and whitespace checks pass.
- Isolated browser main/optics/movie/sweep flows pass, no JS errors: main config C2.5
  gives energy_pJ/energy_au2.5, pJ metric label; test uses current Setup C4 without
  main reset and has no old scale input. Existing mobile/+30% layout passes.
  Logs /tmp/diodesim-movie-20261210-0z022ax2.

Activation: restart Python server and hard-refresh browser. No C rebuild. Existing
checkpoints load with their saved C(default1 for older files). Live user server/
runs were not changed. Full regression result follows below.

Outstanding: experimental C calibration and consistent carrier–photon energy
exchange still remain; setting unit labels/tuning saturation does not establish
those. Individual pulse energy segmentation is not implemented; the main metric
continues to sum output over the full latest cavity window. Average output power
is exported as a metric but no additional UI card was added.

Final full regression: **216 passed in110.23s**, DIODESIM_THREADS=2, isolated local
socket permission. No unresolved failures. No further numerical changes after
this run; only this completion record was appended.

## Cavity overview chart width — 2026-12-20

Full round-trip output now spans the Cavity overview grid using the existing
wide card class. The other cards use the standard responsive columns.
Verified the markup and grid rule and ran the client progress checks. No new
issues identified. Refresh the browser to see the layout.

## Cavity overview graphics update interval — 2026-12-20

Added Round trips per graphics update next to the run length. It accepts
integers from 1 to 100, defaults to 1, and applies on Start or Continue.
The worker builds a graph snapshot at that interval and always publishes a
full snapshot on manual pause or completion. Every round-trip boundary still
publishes counts, simulation time, and the latest calculation timing statistics.
The completed-round-trip tile now reads the live progress payload.

Verification passed 21 worker and HTTP tests plus all existing Node checks.
No outstanding issues identified. Restart the Python server and refresh the
browser to activate the change.


## Equation summary PDF — 2026-12-22

User requested saving the preceding answer as a PDF in the project. Created
DIODE_UPDATE_EQUATIONS.pdf (3 A4 pages): current absorber/gain population
equations, analytic fine-step update, bidirectional field update and diffraction,
spacing/time-step derivation, hard-coded constants, unit convention/model limits,
and parameter-to-Experiment-setup field table. Typeset with LaTeX and scalable
fonts. Rendered and visually inspected all three pages; equations/table fit and
are readable. No simulation code, configuration or running server changed.
No outstanding work for this export.

## Meaning/limitations of absorber recovery bias law — 2026-12-22

User asks why spontaneous-emission lifetime is absent and why b² appears in
taua=tau_ref/(V/4.8V)². Clarify explicitly: square and20ps default are provisional
choices, not derived from this diode or fitted measurements. Single taua is an
effective recovery time, potentially including carrier extraction, nonradiative
and radiative recombination. Independent first-order channels add rates only as
an approximation; do not append radiative loss to an already total measured taua
and double-count it. The field's phenomenological noise is separate and not a
calibrated carrier-photon spontaneous-emission ledger. Reverse bias can remove
carriers without a photon; fast recovery need not equal radiative lifetime.
Simple low-field drift transit suggests inverse field dependence (including built-
in field), high-field velocity saturation can limit it; neither derives V^−2.
Recommend measured pump-probe recovery versus bias, possibly density-dependent or
multi-timescale, replacing provisional law. Primary context: Karin et al., APL64,
676–678(1994), DOI10.1063/1.111058, bulk/SQW GaAs/AlGaAs (not a calibration of this
InGaAs device). No code/parameter/PDF changes in this explanatory turn.

## Single-pulse sweep overlay controls — 2026-12-22

Added independent alignment and vertical-scale selectors to the final pulse
chart. The defaults center the peaks at zero and use the shared physical
power-density scale. Common time plots the sampled output peak locations on
the same cavity axis, with a shared seam reference. Match tops normalizes each
positive peak to one. Both selectors work on completed sweep data.

The dashed original uses the stored input lineout from the first successful
sweep point at the same lateral sample and time window. Its peak is placed at
the mean displayed output peak time. For initial-energy sweeps the legend
identifies the reference energy. The sweep API and JSON export now include this
original profile and the cavity period used for alignment.

Verification covered both solver backends (62 tests), all Node checks, and an
isolated Chrome workflow with the overlay, both selectors, and responsive layout.
No outstanding issues identified. Restart the Python server, refresh the browser,
and start a sweep to capture the input profile.

## Git synchronization and merge recovery — 2026-12-23

User requested fixing Git problems and merging. Initial main6e96416 was four
commits behind origin/main814da84, with a staged18-line absorber recovery note in
PROJECT_NOTES.md. No merge/rebase was in progress and no source changes were lost.
Fetched origin, preserved the staged note as commita3e809f, and merged origin/main.
The only conflict was simultaneous appended sections in PROJECT_NOTES.md; retained
both the full local recovery-bias explanation and incoming sweep-overlay controls
entry. Incoming code/PDF changes otherwise merged without manual edits. Both
existing and incoming equation PDFs retained. No reset, rebase, force update,
server restart or remote push performed.

Recovery backup: /tmp/diodesim-git-recovery-20261223 contains the original HEAD,
staged/unstaged patches and complete pre-merge notes. Verified merged notes retain
all original local text exactly and the incoming overlay entry exactly once.
Git connectivity check passed. All seven existing Node checks passed, including
new alignment/normalization/original-pulse overlay controls. Full Python regression
result and final merge commit verification recorded below before completion.

Next: merged main is ready for normal use and can be pushed when requested.
No remaining implementation work was introduced by this Git-only repair.

Full merged-tree validation:220 tests passed in68.73s, DIODESIM_THREADS=2,
with isolated HTTP sockets. No unresolved failures or conflict markers remain.

## Shared single-pulse/sweep plot window — 2026-12-23

The single-pulse “Plot window around the original pulse” selector now also controls
sweep final pulse overlays and gain/absorber N histories. User confirmed both pulse
and N charts should zoom. Removed the duplicate sweep capture-window input; Start
sweep reads the shared selector. It also redraws completed sweeps immediately,
including when no individual test pulse exists. Existing alignment, power scale,
match-tops and dashed original-reference options remain available.

Sweep profiles retain bounded extrema-preserving lineouts for 20/100/500 ps and
full cavity, so changing the window after completion preserves local detail.
Root profile fields remain backward compatible; preset curves are exported under
profile.windows, with key "0" meaning full cavity. API now accepts zero for full
window. Memory stays bounded per run; no additional fields or checkpoints saved.
Pulse zoom follows pulse peaks. Each N chart retains elapsed initialization time,
fixed N limits 0–1, and a common zoom centered on the largest departure from initial
N across runs in that section. Zoom stays inside the recorded interval; flat
histories center on the interval midpoint. Full window shows complete N history.
Energy-versus-parameter data and simulation evolution are unchanged.

Updated UI guidance, HOW_TO_RUN and README. Numerical tests: 63 passed, covering
both solver backends and exact preset-window samples, seam wrapping, peak/scale
preservation and bounded transport. Node control checks passed including sweep-only
redraw, shared-axis alignment, preset switching and N zoom limits. Isolated Chrome
smoke/optics/animation workflows passed, including shared-window changes after a
sweep without advancing either test or main simulation. HTTP verification result
recorded below when complete.

Activation: restart Python server and hard-refresh browser; no C rebuild. Rerun
older completed sweeps to acquire all preset windows (legacy data shows a warning).
Existing carrier-history extrema reduction remains in use at long durations.
No new physics or outstanding implementation issues introduced. Suggested next:
inspect experimental sweep overlays with the shared zoom and existing alignment
options. User server/runs and NOTES_TO_MYSELF.md were not modified.

HTTP verification: all 12 server tests passed, including full-window sweep API
and exported preset windows. Total targeted Python result: 75 passed. JS syntax
and diff whitespace checks passed. Browser logs: /tmp/diodesim-movie-20261210-yo0r03pl.

## Combined setup files and automatic optics link — 2026-12-24

User requested a first transition stage: automatically consider Optics in Setup,
one configuration download including both editors under a distinct filename,
partial configuration loading, and continued support for separate Load optics.
Implemented in browser code only; solver/API/C and numerical state formats unchanged.

Experiment setup now offers “Download configuration + optics”, producing
`diodesim-setup.json` with `{format:"diodesim-setup",version:1,config:{...},optics:{...}}`.
`config` is server-validated; `optics` retains both axes, all lenses, source
waist/divergence conventions, pulse spacing and drawing preferences. Both are
captured together before async validation so intervening edits cannot mix versions.
Load configuration accepts that format, legacy flat config objects and partial
JSON. Supplied nested objects merge; arrays replace as units. Unspecified settings
are preserved. Overlapping quantities in a supplied optics block determine the
final optical geometry. Validate optics/calculation and server config before
replacing either editor, retaining the previous setup on invalid uploads. The
file input resets after success/failure. Unknown solver keys remain API errors.

Removed the optics staging button and legacy unlink button. Every valid optical
edit, reset, copy or separate optics-file load synchronizes Setup immediately.
New runs, main sweeps, Create/reset test pulse and pulse sweeps all use a common
readDraft path that reads current optics, validates geometry and builds full
slow-axis maps. Invalid optics prevent starting/exporting a setup. Explicit
Setup delay-only mode is preserved, as is the temporal-filter bypass. Setup and
Optics filter selectors synchronize. Shared wavelength, chip length, group index
and stripe width synchronize in either direction; Optics total-length changes
preserve the current gain/absorber ratio. Setup-to-Optics synchronization suppresses
callback rebuilds so typing does not replace the active Setup input.

Separate Download optics and Load optics remain operational for this intermediate
stage. Browser optics storage also remains; reloading preserves that working copy
instead of overwriting edits with the last run's geometry. Explicit checkpoint
restore populates geometry from the checkpoint; other optical drawing controls
remain from the working copy. Setup imports/optics edits never modify running or
paused fields. Start new run applies geometry; Continue still updates only the six
supported operating parameters. Fast-axis geometry remains drawing-only.

Updated README, HOW_TO_RUN and UI descriptions, removing staging instructions.
All seven Node suites passed, including new combined-file round-trip, nested
partial merge, legacy geometry, version validation and invalid optical-input
checks. JS syntax and diff whitespace checks passed. Isolated browser smoke,
optics and animation workflows passed. Browser coverage includes automatic draft
updates, combined download and restore, partial current-only import, separate old
optics import, shared Setup wavelength edits, working-copy reload, unchanged main
state, new-run geometry application, responsive layouts and existing workflows.
Browser logs: /tmp/diodesim-movie-20261210-w4ssugzd. No Python/C changes required
additional numerical tests. User server/runs and NOTES_TO_MYSELF.md untouched.

Activation: refresh browser (hard refresh if cached); no C rebuild or server restart
required. Suggested next: use combined setup files for transfers; retain separate
optics import until the user requests removal. No new outstanding issues; calibration
and energy-conservation model questions in earlier notes remain open.

## Stop idle browser polling — 2026-12-24

User confirmed idle polling is unnecessary, especially after a single-pulse test
has completed. Main poll now requests only active channels: main state when
starting/running/recording, and main sweep when starting/running/pausing. It makes
no requests when both are inactive. Beam-test timer no longer polls merely because
the tab is visible; it refreshes only while the test or its sweep is running.
Timers remain lightweight local callbacks; idle callbacks send no HTTP requests.

Initial page load, explicit actions, lineout/window controls and opening the test
tab still fetch required state. Starting/advancing/resuming work refreshes status
and enables active polling; the completion snapshot/results are obtained before
polling stops. A pending main-sweep pause/resume/stop flag preserves polling until
the asynchronous command is reflected in server state, avoiding a resume race
where the first response still reports paused. Errors/completion/stopping clear
that pending state. Browser does not auto-detect other windows' actions or server
disconnections while idle; refresh/reopen the relevant tab to check server state.
Simulation processes, numerical stepping and data collection are unchanged.

Verification: all seven Node suites passed. Added coverage for no idle requests,
active test/sweep refresh and stopping after completion, independent main/sweep
poll gates, startup and pending resume. Isolated Chrome smoke/optics/animation
workflows passed, including an observed 2.2-second interval with zero API requests
on a visible completed test bench after test and sweep completion. Existing main
run, test advancement, recording and sweep completion still update normally.
JS syntax and whitespace checks passed. Browser logs:
/tmp/diodesim-movie-20261210-y7_pvau4. Updated HOW_TO_RUN.md.

Activation: refresh browser; no server restart or C rebuild. No outstanding issues
introduced. Suggested next: normal test-bench use and confirm quiet idle server
logs. Existing user edits, server/runs and NOTES_TO_MYSELF.md preserved.

## Bulk / quantum-well / quantum-dot distinction — discussion 2026-12-24

User asked whether the broad planar active region should be understood as quantum-
well-like rather than quantum dots and whether equations are affected. Clarified:
lateral width / optical mode height do not establish electronic confinement.
Quantum wells require a nanometre-scale carrier-confining heterostructure in the
vertical direction; a ~1 µm optical mode can overlap much thinner active layers.
Bulk versus QW remains unverified pending the epitaxial layer stack; no evidence
requires adopting QD-specific physics. Preserve the previously reported continuous
InGaAs structure and do not silently classify it as QW.

Reviewed solver.py and native engine: current single normalized N(x,z), saturable
gain/absorption and amplitude-phase coupling are phenomenological, not an explicit
QD capture/escape/level-occupancy model or a microscopic QW model. Bounded N alone
does not establish a QD assumption. Field grids/diffraction need no automatic change.
Device structure affects gain/absorption-vs-density/frequency, optical confinement,
active thickness (sheet vs volume carrier density), recombination/transport,
saturation, index response and recovery; these need measured or structure-derived
parameters for quantitative calibration. Distributed carrier diffusion and ultrafast
material response may require extensions if measurements demand them, independently
of broad stripe geometry. No equations, parameters or code changed in this discussion.

References consulted: University of Paderborn Optoelectronic Semiconductor Devices,
lecture 9 (QW layer structure); Viktorov et al., Applied Physics Letters 88, 201102
(2006), Model for mode locking in quantum dot lasers (QD carrier capture/escape).
Next: obtain the growth stack / active layer thickness and QW count if present;
continue gain/absorption/recovery calibration. Existing calibration limitations remain.

## Single-pulse initial plot window — 2026-12-30

Create/reset now applies the selected “Plot window around the original pulse”
through the existing lineout API before refreshing the initial chart. The selector
is preserved; lineout x and current-curve shift still reset to zero. This avoids
showing the backend's default 100 ps window when another option is selected.
No backend or numerical changes were needed.

All seven Node suites, JavaScript syntax and diff whitespace checks passed.
Regression coverage verifies initialization → selected lineout → chart refresh
ordering for 20, 100, 500 ps and full cavity, including resets with nonzero x/shift.
No new outstanding issues. Refresh the browser to activate; no server restart
or C rebuild required. Suggested next: confirm the initial view with the preferred
window during normal test-bench use.

## Passive test peak-density increase — investigation 2026-12-30

User observed a rising single-pulse lineout with gain/absorber disabled. Read-only
inspection of the paused local test confirmed all three switches OFF, step550,
1pJ input, energy0.9999989125pJ, x sampled at−3.515625µm. Isolated reproduction
using its exact config/spec reproduced the center-line peak increase from
0.001094519 to0.001234154 W/µm (~13%), while transverse-integrated peak power
remained ~0.0938W (initial0.09394W). Lateral RMS width narrowed from34.06 to30.12µm.
At step850, after diode exit, peak density0.001227292W/µm and energy remained
0.9999989125pJ. Thus this observation is spatial redistribution, not net gain.

Gain/absorber OFF removes their amplitude/phase response, while diffraction,
arm ABCD optics and enabled GDD remain. Arm profiles are facet-referred and full
arm transforms are lumped at return to the diode; profiles in an outgoing delay
buffer stay fixed until the next lumped transform. This explains an apparent
entrance change followed by a persistent higher lineout after exit. No automatic
group-index power multiplier is applied. No source changes in this investigation;
live simulation was not advanced or reset. Outstanding limitation: arm plots do
not represent continuously evolving beam profiles between individual lenses.
Suggested next: compare total energy and transverse-integrated power alongside
local density when evaluating passive propagation.

## Diode boundaries on the single-pulse chart — 2026-12-30

User accepted the existing lumped-arm entrance step and explicitly requested
leaving that propagation behavior unchanged. User then requested diode limits
and the gain/absorber transition on the single-pulse comparison chart.

Snapshots now export nominal physical diode-section intervals in travel-time ps
for both rightward and leftward passages, using the active test configuration,
group index, orientation and discretized right-arm delay. Each complete diode
passage spans L*ng/c (58.37371666ps for5mm andng3.5). Section boundaries use the
configured physical lengths; placement retains the existing section/substep-grid
approximation of the pulse's unfolded cavity coordinates.

Chart annotations shade gain pale teal and absorber pale violet, with vertical
dashed facet/transition lines and direction labels where space permits. Bands
repeat across the cavity seam and clip to the selected view without expanding
its axes. Markers stay on the unshifted cavity axis when the current curve is
shifted for comparison. The chart caption reports total diode transit time.
No propagation, normalization, material switches or initial conditions changed.

Verification:32 single-pulse Python tests passed (including4 new section-coordinate
cases); all8 Node suites passed, including new chart-region coverage. JavaScript
syntax and diff whitespace checks passed. An isolated server/headless Chrome check
verified the58.37ps caption, wrapped marker labels, all plot windows, mobile redraw
and zero JavaScript exceptions. Screenshot:/tmp/diodesim-diode-markers.png.
User server/test state was read earlier but never advanced, reset or restarted.

Activation: restart the Python server and refresh the browser to load the new
snapshot metadata and client. No C rebuild. No new outstanding issues; existing
lumped-arm visualization and physical-calibration limitations remain. Suggested
next: inspect the marked diode in the100/500ps window during normal pulse stepping.

## Whole-picture shift beside the plot window — 2026-12-30

The plot-window selector now occupies half its control row. To its right,
“Shift whole picture (ps)” accepts a signed numeric offset: positive moves right,
negative moves left. Both comparison curves and the diode/section markers move
together within fixed time-axis bounds. The additional current-curve shift remains
independent; Align and Reset display shift still affect only that offset.
Create/reset preserves the new whole-picture shift and selected window.

The lineout API/worker accepts plot_shift_ps and snapshots return its applied
value and plot_bounds_ps. The offset is applied before view selection and bounded
display reduction, allowing samples outside the previous window to enter the view
without losing fine detail. Full-cavity views wrap shifted samples at the seam.
Physical diode-section metadata remains unchanged; browser markers add the common
offset. Inputs share equal widths with aligned bottoms on desktop and mobile.
Sweep charts and numerical evolution are unchanged. Updated HOW_TO_RUN.md.

Verification:38 single-pulse Python cases and the targeted single-pulse HTTP test
passed, including preservation across advancement and atomic invalid-input rejection.
All8 Node suites, JavaScript syntax and diff whitespace checks passed. Isolated
Chrome verified signed shifts of both peaks, fixed axes, unchanged step/energy,
independent current shift/reset, all windows, equal adjacent control widths on
desktop/mobile and no JavaScript errors. Live user server/test was untouched.

Activation: restart the Python server and refresh the browser; no C rebuild.
No new outstanding issues. Existing lumped-arm entrance behavior remains accepted
and unchanged. Suggested next: use the common shift to position the diode/pulses,
then the current-only shift to compare pulse shapes.

## Additional plot windows — 2026-12-30

Added50ps and250ps to the shared plot-window selector, keeping100ps as default.
New sweeps retain bounded profiles for both additional presets, so the shared
selector works after sweep completion as well as on the individual test chart.
Existing independent/current and whole-picture shifts are unchanged. Older sweep
profiles missing the selected preset now show the existing rerun guidance.
Updated README/HOW_TO_RUN and existing control/profile/API checks.

Verification:35 sweep Python tests, the pulse-sweep HTTP integration test, Node
beam controls, JavaScript syntax and diff whitespace checks passed. No new
outstanding issues. Restart the server and refresh the browser; rerun older sweeps
to capture the added windows. No C rebuild or propagation changes.

## Advance/inspect action placement — 2026-12-30

Moved the existing Advance steps / Advance one round trip / Pause test button row
to the bottom of the Advance and inspect card, below its statistics. Existing
button IDs and behavior are preserved. Node beam-control checks and diff whitespace
check passed. Refresh the browser to activate; no server restart needed.
No outstanding issues or further work required for this placement change.

## Zero recovery inputs and pulse recovery sweeps — 2026-12-31

Gain recovery and absorber recovery at4.8V now accept finite values0–1e7ps.
Configuration retains the raw input, including zero, for Setup/export/checkpoints.
A shared effective-time property uses max(value,1e-9ps) for both references; epsilon
matches their previous minimum accepted value. Python stepping and Python-built
native coefficients both use this floor, including the gain pump/recovery drive.
Absorber voltage scaling applies after the reference-time floor. Existing accepted
positive recovery inputs retain their original calculation. Negative/nonfinite/
boolean/out-of-range values remain invalid. No C ABI/source/binary change needed.

Single-pulse sweep Parameter now includes Gain recovery(ps) and Absorber recovery
at4.8V(ps), with readable chart/legend labels. They use the ordinary config-update
path per fresh pulse and support ranges starting at0. Main noise-sweep options
remain as before. UI guidance identifies the material switch needed for each scan
and the numerical epsilon in Setup. Updated MODEL/README/HOW_TO_RUN.

Targeted verification:64 runtime-parameter/sweep Python cases passed, including
both backends, zero/tiny-positive equality to explicit epsilon, finite bounded
evolution, raw-value checkpoint retention/exact replay, zero Continue updates,
invalid recovery inputs and fresh recovery-sweep/direct-test agreement. All8 Node
suites and JS syntax/whitespace checks passed. Isolated Chrome confirmed Setup0
values, pulse creation/advancement, both0/5/10ps recovery sweeps, unchanged individual
test during sweeps and no JS errors. Full regression result is recorded below.

Activation: restart Python server and refresh browser; no C rebuild. User live
server/test was not reset, advanced or restarted. No new outstanding implementation
issues; recovery laws remain phenomenological and need experimental calibration.
Suggested next: scan recovery times with the corresponding material enabled and
compare pulse energy/shape and carrier histories.

Full regression:253 tests passed in70.64s with DIODESIM_THREADS=2, including
isolated HTTP/process tests. No unresolved failures. Final diff whitespace check
passed; no numerical changes after this run.

## Standing permission to run tests — 2026-12-31

User explicitly grants permission to run newly created DiodeSim tests without
asking again, including tests needing local sockets or headless Chrome. Use
isolated temporary servers, browser profiles and test data, preserving live user
simulations and saved runs. This authorization does not override sandbox approval
requirements; request tool-level escalation where required and reuse appropriately
scoped approved commands. No additional conversational confirmation is needed for
running project tests within this scope.

## Intensity-FWHM pulse sweeps — 2026-12-31

Added Intensity FWHM(ps) to the single-pulse sweep Parameter selector (duration_ps).
Each fresh point overrides the pulse-definition duration while holding the initial
energy and other settings fixed. All requested durations are validated before
starting against ordinary BeamTest bounds:2dt through one eighth of the cavity
period. Invalid ranges leave existing sweep results intact. Main noise-sweep
parameters and numerical propagation are unchanged.

Sweep rows export initial_duration_ps; the initial-profile reference exports
duration_ps. During duration scans the dashed-original legend identifies that
first successful input's FWHM. Updated chart labels, UI guidance, README and
HOW_TO_RUN. Existing energy/recovery sweeps retain their behavior.

Verification:88 pulse/sweep Python tests plus the pulse-sweep HTTP integration
test passed. Includes both backends, fixed-energy10/20/30ps scans, gain ON/OFF,
direct individual-test agreement, original-spec preservation and invalid later
range-point rejection. All8 Node suites, JS syntax and whitespace checks passed.
Isolated Chrome verified the selector, completed10/20/30ps scan, input-energy
preservation, reference legend and unchanged individual test, without JS errors.
User live server/runs were untouched. Tests ran under standing authorization.

Activation: restart Python server and refresh browser; no C rebuild. No new
outstanding issues. Suggested next: choose Intensity FWHM and a duration range
appropriate to the configured time sampling and desired pulse-energy comparison.

## Final pulse FWHM in sweep results — 2026-12-31

Each completed single-pulse sweep point now measures final intensity FWHM after
its last requested step, at the selected Pulse overlay x (same sample as the pulse
overlay). The full-resolution circular cavity lineout is used before display
reduction or window selection. Nearest half-maximum crossings around the strongest
peak are linearly interpolated; seam-crossing pulses are handled continuously.
Separated lobes are not combined into a multi-pulse width. No signal or no bounded
half-maximum crossings returns null, displayed as a dash.

Added Final FWHM(ps) to the summary table. Results/API/JSON export final_fwhm_ps,
and profiles also include fwhm_ps. Failed or older records without a measurement
show a dash. Alignment, vertical scale and plot-window changes cannot change the
stored measurement. No numerical evolution or additional advancement was added.
Updated UI measurement guidance, README and HOW_TO_RUN.

Verification:99 pulse/sweep Python tests and the pulse-sweep HTTP integration test
passed. Coverage includes exact interpolated crossings, seam invariance, intensity
scale independence, multiple peaks, zero/unbounded signals, full-resolution Gaussian
accuracy across all plot windows, and both backend results matching direct final
lineout measurements. All8 Node suites, JS syntax and diff whitespace checks passed.
Isolated Chrome verified API/table values and invariance under zoom/normalization,
with no JS errors. Screenshot:/tmp/diodesim-sweep-fwhm.png. Tests used standing
authorization; live user simulation/test state was untouched.

Activation: restart Python server and refresh browser, then rerun sweeps to populate
the new metric. No C rebuild. No new outstanding issues. Suggested next: compare
initial-duration sweep values with the new final-width column, using adequate dt.

## Opposing-pulse initial state and Pulses test bench — 2026-12-31

Renamed navigation/page title to Pulses test bench and sweep heading to Pulses
parameter sweep. Initial state replaces Direction at pulse center, with Rightward,
Leftward and Two opposing options. Two opposing reveals separate pulse2 controls
for intensity FWHM, Gaussian radius, energy, physical center and HG order. Pulse1
uses the main fields and starts rightward; pulse2 starts leftward. Shared switches
apply to both. Single modes ignore hidden second-pulse inputs. Expanded forms keep
the Advance/RT/Pause actions anchored at the bottom of Advance and inspect.

BeamTest accepts initial_state plus nested second_pulse while preserving legacy
direction-only definitions. Defaults for omitted secondary parameters copy pulse1
with its position mirrored about the chip center. Both definitions are validated
before seeding. A shared seed routine normalizes each pulse independently using
unique residence cells, then adds fields and substep/arm histories into one solver
and one carrier population. It generates one storage block at a time, without
allocating another solver. No final combined-field renormalization is performed.
Actual same-branch coherent seed overlap near mirrors is preserved/reported, with
the resulting initial total used for the energy ratio. The underlying shared-N
model still has no coherent counterpropagating carrier grating or new physics.

Snapshots export initial_state and both validated pulses; sweep rows export
initial_pulses and original-profile metadata includes pulse_count. Energy/FWHM
sweeps vary pulse1 only and leave pulse2 fixed; material/optics scans affect the
shared config. Metrics sum all stored light and final FWHM remains the strongest
final lobe at the selected overlay x. Reference legends identify a paired original
and total-energy / pulse1-duration reference. Zoom/shift behavior is retained;
the zoom center is pulse1, and Full cavity window shows both unfolded branches.
Updated README, HOW_TO_RUN and MODEL with these conventions.

Targeted verification:127 pulse/sweep/power-unit tests passed, including both
backends and K1/K5 seeding, independent-sum equivalence, 5pJ combined initialization,
lossless propagation, shared absorber response to both intensities, invalid pulse2
inputs, checkpoint replay, and pulse1-only sweep overrides. All8 Node suites and
JS syntax/whitespace checks passed. Isolated Chrome verified renamed titles,
secondary controls,5pJ initialization with both branches visible, advancement,
two-pulse sweep and responsive desktop/mobile layout including bottom buttons;
existing shifts, recovery/duration sweeps and FWHM table checks also passed, with
no JS errors. Screenshots:/tmp/diodesim-two-pulses-{1536,430}.png. Full regression
result recorded below when complete. Live user server/runs were untouched.

Activation: restart Python server and refresh browser; no C rebuild. No new
outstanding implementation issues. Suggested next: choose Two opposing, set both
positions/energies/durations, use Full cavity window and enable shared material
interactions when exploring a collision. Existing calibration/model limits remain.

Full regression:292 tests passed in119.10s with DIODESIM_THREADS=2, including
isolated HTTP/process tests. No unresolved failures. Final diff whitespace check
passed; no implementation changes after this run.

## Show both opposing pulses by default — 2026-12-31

User selected Two opposing but saw only one pulse after Create/reset. Read-only
inspection of the live state confirmed both1pJ seeds and2pJ total at step0. The
250ps window around pulse1 hid pulse2: unfolded centers4769.967ps and2376.644ps
are2393.322ps apart. No pulse was missing from initialization.

Choosing Two opposing now selects Full cavity window as the default view for
Create/reset. Explicitly choosing a narrower window afterward remains supported
and is honored on creation, preserving earlier window-selection requirements.
No pulse fields, propagation or backend changes. Updated UI hint/README/HOW_TO_RUN.
Node controls verify the automatic full view and an explicit250ps override.
Isolated Chrome verified full view without setting it manually, both peaks,
and existing paired creation/advance/sweep workflows. Syntax/whitespace checks
passed. Live user test was inspected only, never reset, advanced or changed.

Activation: refresh browser; no server restart needed. For the current test,
select Full cavity window directly to reveal both pulses without reinitializing.
No new outstanding issues.

## Physical-z total-power-density chart — 2026-12-31

Added Total power density versus physical z directly below Current carrier
population N in the Pulses test bench. The axis is physical mm relative to the
diode center (z0=L/2), with a fixed centered field of view defaulting to−20…+20mm.
Independent Lateral x(µm) and Half-range about diode center(mm) inputs update this
chart without stepping. Gain/absorber shading and dashed facets/transition use
actual section lengths/orientation and are drawn once, not periodically repeated.
The plotted current density is C(|E+|²+|E−|²) W/µm at the sampled x, with no optical
fringe term or lateral integration. Opposing pulses now move in opposite directions
on this view. Temporal comparison shifts/windows do not change it.

The readout folds arm residence samples at each modeled mirror and combines
outgoing/returning directions with material/substep samples on a common physical
grid. K−1 arm compensation samples are placed within the material facet half-section
transits using group velocity; other arm samples use air velocity. A selected-x
read avoids extra full lateral-grid copies. Directional intensities are interpolated
and summed before bounded extrema-preserving transport (≤2000 samples). View data
is clipped to the requested range and mirror limits. Arm profiles keep the accepted
facet-referred lumped-optics convention; no lens-to-lens or new propagation model
was introduced. Fields, RNG, carrier state, numerical energy and stepping are unchanged.

Snapshots export spatial with centered z_mm, total/rightward/leftward densities,
sampled/requested x, half-range, section geometry and cavity limits. Existing
lineout commands accept optional spatial_x_um and spatial_half_range_mm; all view
coordinates are validated atomically. Create/reset applies the current new display
controls along with the previous temporal controls. New inputs align in equal
columns on desktop/mobile. Updated README/HOW_TO_RUN/MODEL.

Verification:304 Python regression tests passed in74.54s, DIODESIM_THREADS=2,
including isolated HTTP/process tests. New cases cover air motion ±cΔt in both
backends with K1/K5, initial physical placement, summed/scaled directional density,
both section orientations, bounded transport/mirror limits, time-shift independence,
read-only state and invalid display-control rejection. All8 Node suites, JS syntax
and diff whitespace checks passed. Isolated Chrome verified chart placement,
default±20mm, opposite peak motion, independent x/range updates without advancement,
time-shift invariance and desktop/mobile layout with no JS errors. Screenshots:
/tmp/diodesim-spatial-{1536,430}.png. Live user simulation/test was untouched.

Activation: restart Python server and refresh browser, then Create/reset test
pulses; no C rebuild. No new outstanding issues. Suggested next: use Two opposing
and advance short increments to inspect approach, passage and material interaction
in the centered physical view. Existing arm/calibration limitations remain.

## Optional per-pulse sweep summary — 2026-12-31

Added Show separate final metrics for pulse1 and pulse2 above the sweep summary
table. It reveals six additional columns: final energy(pJ), energy/own initial
energy and FWHM(ps) for each initial pulse, alongside existing total metrics.
User clarified matching by original traveling direction rather than reversed
physical order. Final rightward/leftward peaks therefore match the corresponding
initial directions regardless of left/right position. This is a direction label,
not pulse-history tracking through mirror reflections. Arm return direction is
included in classification using the same geometry as the physical-z chart.

Every paired sweep point now retains compact final_pulses (two nullable slots)
and pulse_detection metadata in results/API/JSON. The display option can be toggled
after completion without new API requests or a rerun. Old or single-pulse records
show dashes when the option is enabled. Energy ratios use each point's own initial
pulse energies, including pulse1 energy sweeps. Existing totals/plots remain.

Analysis uses full-resolution unique-residence power integrated across all x;
up to64 strongest local maxima above1e-8 of the global peak are checked for disjoint
half-maximum lobes. Two lobes are partitioned at the minima in their circular gaps,
counting every sample once and retaining background. Energies integrate power*dt
in each basin. Each FWHM uses the selected overlay-x intensity and interpolated
crossings within its basin, independently of display windows/normalization.
No signal/CW yields no pulse; one survivor fills its direction's slot and leaves
the other null. More than two resolved lobes or two in the same direction leave
the pair ambiguous/null. A local transverse node may leave just its FWHM null
while energy/ratio remain valid. Null metrics display —. No evolution/RNG/C ABI
or binary changes. Updated README/HOW_TO_RUN/MODEL and table guidance.

Verification:316 Python tests passed in76.90s, DIODESIM_THREADS=2, including
isolated HTTP/process tests. New checks cover separate energies and ratios,
interpolated/seam-wrapped widths, direction matching independent of initial spatial
order, opposing directions at identical final z, one missing pulse, lateral-node
missing FWHM, dark/CW/ambiguous signals, weak pulses, exact energy partition,
window/x independence and both backends' paired sweeps. All8 Node suites and JS
syntax/whitespace checks passed. Isolated Chrome verified post-completion toggling,
API/table agreement, missing-pulse dashes, preserved totals and no advancement,
without JS exceptions. Screenshot:/tmp/diodesim-separated-summary.png. Live user
server/runs were untouched; tests used standing authorization.

Activation: restart Python server and refresh browser, then rerun older sweeps
to capture the additional measurements. Enable the checkbox above their summary
table. No C rebuild. No new outstanding issues; peak/identity conventions are
documented diagnostic assumptions. Suggested next: inspect per-direction energy
and width changes across the user's two-pulse parameter scans.

## Initial/current styles and starting physical shapes — 2026-12-31

Swapped the Initial versus current pulse chart styles: original/start is now
dashed orange, current is solid teal. The current curve draws first and the
starting reference last so the orange dashes remain visible when they coincide.
Updated both static and live captions.

Added starting-pulse shapes to Total power density versus physical z, using the
same styles and one shared vertical scale that includes both initial and current
peaks. spatial_lineout can now fold the immutable initial residence-intensity map
as well as live complex fields. Snapshots add spatial.initial with its independently
bounded z_mm/total curves. This uses the existing initial disk map without new
stored fields; it remains fixed as fields/history indices evolve, while resampling
the chosen spatial x/range. Temporal shifts still do not affect physical positions.
No propagation, normalization, sweep metrics, C code or state format changed.
Updated README/HOW_TO_RUN/MODEL.

Verification:151 targeted pulse/sweep/power-unit cases passed. Expanded physical
reference assertions passed in all12 physical-z cases, covering initial/current
agreement at creation, unchanged starting shapes after advance, both backends and
K1/K5, and bounded wide-view transport. Two isolated API integration tests passed,
including reference persistence across advancement and lineout updates. All8 Node
suites, JS syntax and diff whitespace checks passed. Isolated Chrome verified
both charts' actual colors/dash styles, immutable starting shapes after advancement,
and existing controls/summary workflows with no JS errors. Screenshot:
/tmp/diodesim-initial-overlays.png. Live user simulation/test was untouched.

Activation: restart Python server, refresh browser and Create/reset test pulses
to load the new physical reference payload; no C rebuild. No new outstanding
issues. Suggested next: compare the orange starting outlines with the evolving
teal curves while stepping opposing pulses through the marked diode.
