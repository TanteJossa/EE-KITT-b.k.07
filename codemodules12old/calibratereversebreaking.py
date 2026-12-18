import time
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import csv
import os

from modules.manager import manager
from modules.module1.kitt import KITT

comport = 'COM4'
car = KITT(
    comport,
    manager.BEACON_CARRIER_FREQUENCY,
    manager.BEACON_BIT_FREQUENCY,
    manager.BEACON_REPETITION_COUNT,
    manager.BEACON_CODE,
)

try:
    start_time = time.time()
    while time.time() - start_time < 4:
        car.set_speed(165)

    second_time = time.time()
    while time.time() - second_time < 0.5:
        car.set_speed(140)
finally:
    car.stop()
    car.close()


# for 160, the reverse time is 0.5, for 17.6 V
# for 165, the reverse time is 0.5, for 17.6 V