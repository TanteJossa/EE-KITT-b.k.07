# KITT

This is our KITT car project. The control center puts driving, recording and
localization on the same page. You can try it with a simulated car first.

## Start the control center

Run these from the project folder. Use a virtual environment if you have one.

```sh
python -m pip install -r requirements.txt
python -m modules.control_center.server
```

Open [localhost:5555](http://localhost:5555) in Chrome. Press Ctrl+C in the terminal to stop it.

## Try it out

- **Drive** — Leave it on **Simulated car**. Click the field, then use the arrow
  keys or WASD. You can also drag the car to a different spot. The purple ring
  shows the latest raw fix. The green car follows the driving model and smoothly
  corrects both coordinates as new fixes arrive. Large jumps need a second
  consistent fix. For the real car, the first fix places the
  model facing up the field (+Y). It keeps using the model between pulses.
- **Beacon** — Choose a 10, 12 or 15 kHz carrier or enter 3001–20000 Hz.
  Pulse rate controls how often the code repeats. **Sim volume** scales
  simulated audio from silence to full amplitude. The serial interface has
  no speaker volume control. Restart a running beacon to apply changes.
  Real tracking, calibration and challenges use the default 15 kHz carrier.
  Choose **Run burst** or **Run continuously**. **Record test reference** opens a quarter-speed
  preview. Pick a mic, adjust the start and end in milliseconds, then click
  **Update clip**. **Auto trim** finds the pulse again.
- **Record audio** — Capture a five-channel WAV and play a quarter-speed
  preview of the strongest mic.
- **Load mic positions** — Above the field, select a saved `mic-positions.json`
  from the control center or the calibration script. The file contains
  `mic_positions`, five [x, y, z] rows in centimetres, ordered by channel.
  A JSON array of those rows also works. **Both** overlays the preset and
  uses the custom array. Choose **Preset** to switch back.
- **Localization** — The selected array applies to simulated pulses and new
  tracking and challenge sessions. Click **Listen for pulses** again after
  changing arrays. The center recording uses the preset. For standalone live
  tracking, start the server with `--live --mic-layout mic-positions.json`.
  Under **Localization**, the live microphone check shows peak level in dBFS,
  pulse match per channel, energy around the carrier and delay error in samples.
  If a channel stays quiet, check the selected input ID, driver and channel order.
  A rejected window leaves the last position on the map without refreshing its age.
  The live thresholds in `check_window` still need testing on the field.
- **Calibrate mics** — Capture pulses at four or more known car positions.
  Spread the points around the field, then click **Fit microphones**.

For the real car, switch to **Real car**, use **Scan devices**, pick the car's
COM port, and click **Connect**. You can send a serial command without selecting
a mic. Select a five-channel input before transmitting to localize the pulses
automatically. You can drive from the field while recording and tracking.
Real bursts use a timer because the beacon firmware accepts on and off commands.

## Where stuff is

| Folder | What's there |
| --- | --- |
| [modules/control_center](modules/control_center/) | Browser UI and local Python server |
| [modules/module1](modules/module1/) | Car connection and commands |
| [modules/module2](modules/module2/) | Beacon recordings and reference pulse |
| [modules/module3](modules/module3/) | Microphone calibration and car localization |
| [modules/module4](modules/module4/) | Car motion model used for prediction |
| [Recordings](Recordings/) | Recorded audio used for replay and testing |

Pulses in the mics → time differences → Module 3 position fix → Module 4
motion estimate and prediction.

The notebooks start at [0_Table_of_Contents.ipynb](0_Table_of_Contents.ipynb).
