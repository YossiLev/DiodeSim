DiodeSim static UI concept

Open index.html in a browser. No server or installation is needed.
Keep styles.css and all five HTML files together when transferring this folder.

Views:
  index.html        Cavity overview and proposed live experiment controls
  diode.html        Spatial fields, shared carriers, and carrier grating
  diagnostics.html Optical/RF spectra, compression, autocorrelation, spatial mode
  setup.html       Device, optical arms, material inputs, physics, and resolution
  experiments.html Parameter sweeps and side-by-side saved-run comparison

This is a design for discussion, not a running simulation.
All plots and numerical results are illustrative. No measurement files are loaded.
There is no JavaScript, network dependency, or external font.
Simulation controls are disabled; navigation links and expandable sections work.

The HTML and CSS are editable directly. Plots are inline SVG.

Revision 02 incorporates the user's review:
  - Absorber on either side of the diode; physical left/right coordinates stay fixed.
  - Lateral normalized profiles at both mirrors, both directions at each diode
    facet, and output near/far fields; far field uses angular coordinates.
  - Optional lateral M-squared calculation and temporal weighting controls.
  - Round-trip increment per Start/Continue, with automatic pause at its end.
  - Master random seed and Regenerate seed for a new independent run.
  - Save/load checkpoint concepts for continuation, including every PRNG state.

These remain static proposed controls, not implemented simulation features.

Revision 03 adds the requested Sweeps & comparison view:
  - Parameter range, optional second axis, repeated noise realizations.
  - Noise restart, checkpoint restart, or ordered continuation between points.
  - Shared or independent seed sets; per-job evolution and analysis windows.
  - Planned job queue, result-summary controls, checkpoint and export concepts.
  - Two-run comparison with configuration differences, matching observation
    planes, normalization/alignment choices, and side-by-side example traces.
Sweep rows are unexecuted; comparison curves are illustrative only.
