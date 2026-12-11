"""Microphone coordinates in channel order (cm), from Recordings/set_up.txt."""
import numpy as np

# Row 0 is mic 1 in the recording. Keep that order when drawing or simulating the array.
MIC_POSITIONS = np.array([[0, 0, 50], [460, 0, 50], [460, 460, 50],
                          [0, 460, 50], [0, 230, 80]])
