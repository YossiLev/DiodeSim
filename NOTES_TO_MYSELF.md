# Notes
## Research
- initialize beam with specific values and do N roundtrips
  - beam with central Gaussian pulse
  - continuous wave
  - beam with tem01 mode
- display data change on last 3 roundtrips
  - beam energy
  - pulse length
  - pulse shape (compare images)
v display diode depletion (N) on 2d diode plain (also during animation)
v display of beam in the cavity at 3 different x locations, also for diode depletion at 3 x locations times 2 z locations (center of gain and center of absorber). 

## Usability
v count clock time passage from last continue
v display current counts on navigation pane
- show best three points on the roundtrip
- on chart show point coordinates on mouse hover, distance on mouse down


## Operation

linux

cd /home/yossi/projects/DiodeSim
DIODESIM_BACKEND=c DIODESIM_THREADS=10  systemd-inhibit --what=idle:sleep --why="DiodeSim running" .venv/bin/python -m diodesim


macOS
DIODESIM_BACKEND=c caffeinate -i .venv/bin/python -m diodesim
