# Import necessary libraries
import time
import numpy as np
import pandas as pd
import csv

# Uncomment one of the following lines depending on your setup

#     If you are using the real car, uncomment the next lines and comment 
#     the simulator lines:
from serial import Serial
import sounddevice
import os
print(sounddevice.query_devices())

duration = 3           # in seconds
Fs = 48000              # in Hz
N = int(duration * Fs)  # desired number of samples
mydevice = 4            # if int: specify device number obtained from query

recording = sounddevice.rec(N, samplerate=Fs, channels=5, device=mydevice, blocking=True)
print(recording)
# writing data to csv file
script_dir = os.path.dirname(os.path.abspath(__file__))
filename = os.path.join(
    script_dir,
    'MyRecordings',
    f'recording_mic.csv'
)
with open(filename, 'w', newline='') as file:
    writer = csv.writer(file)
    writer.writerow(['Mic1', 'Mic2', 'Mic3', 'Mic4', 'Mic5'])
    # One row is one instant in time across all five mics.
    writer.writerows(recording)
print(f"Data recording completed and saved to '{filename}'.")