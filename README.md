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
  keys or WASD. You can also drag the car to a different spot. The position
  panel shows the last measured fix, the current estimate and the prediction.
- **Record audio** — Set the pulse count and rate, then capture a WAV. Use
  **Record test reference** to try a mic channel and pick a clip start.
- **Localization** — Replay the center recording or compare the preset mic
  positions with the Willem example. The example uses exaggerated offsets.
- **Calibrate mics** — Capture pulses at four or more known car positions.
  Spread the points around the field, then click **Fit microphones**.

For the real car, switch to **Real car**, use **Scan devices**, pick the car's
COM port, and click **Connect**. You can send a serial command without selecting
a mic. Select the five-channel input for real audio capture and tracking.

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
