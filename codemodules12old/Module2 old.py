# Import necessary libraries
import time
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import csv
import time
import os

# Uncomment one of the following lines depending on your setup

#     If you are using the real car, uncomment the next lines and comment 
#     the simulator lines:
from serial import Serial
import sounddevice

#     If you are using the simulator, uncomment the next lines and comment 
#     the real car lines:
#from KITT_Simulator.serial_simulator import Serial
#from KITT_Simulator.sounddevice_simulator import sounddevice






# establishing connection
comport = 'COM6'
port = Serial(comport, 115200, rtscts=True)
time.sleep(0.1)  # Wait for the serial to open
# port.write(b'S\n')
# status = port.read_until(b'\x04')
# print(status.decode('utf-8'))
# port.close()






# do 100 measurements
# start_time = time.time()                    # Initialize
# current_time = start_time
# delay = []
# for i in range(100):
#     current_time = time.time()
#     # extract left and right distances
#     # TODO: Decode the status response to a string
#     port.write(b'Sd\n')
#     status = port.read_until(b'\x04')
#     text = status.decode('utf-8')
#     #print(text)
# 
#     # TODO: Split the status string into lines
#     lines = text.splitlines()
#     #print(lines)
# 
#     # Initialize variables to hold distance values
#     dist_L = lines[0]
#     dist_L = dist_L[3:]
#     dist_R = lines[1]
#     dist_R = dist_R[3:]
#     print(dist_L , dist_R)
#     
#     time.sleep(0.07)
#     delay_time = time.time() - current_time     # Find current time since initialization
#     delay.append(delay_time)
# 
# print (delay)
# print(sum(delay))





#drive to wall ands save data
# Initialize a list to store recorded data
data = []

# Record data for a specified duration (e.g., 10 seconds)
recording_duration = 10  # in seconds
start_time = time.time()
motor_command = b'M165\n'
port.write(motor_command)

while time.time() - start_time < recording_duration:
    # Send the status command to get the distance readings
    port.write(b'Sd\n')

    # Both sensor readings come in one reply. The 0x04 byte marks its end.
    status = port.read_until(b'\x04')
    text = status.decode('utf-8')
    lines = text.splitlines()
    dist_L = lines[0]
    dist_L = int(dist_L[3:])
    dist_R = lines[1]
    dist_R = int(dist_R[3:])
    print(dist_L , dist_R)

    # TODO: Record current time and distances
    current_time = time.time() - start_time
    data.append([current_time, dist_L, dist_R])

    # Check if KITT is too close to the wall and stop if necessary
    # (you could also create a function to briefly drive backwards to
    # stop faster)
    if dist_L < 230 or dist_R < 230:
        port.write(b'M150\n')  # Stop the car
        
        print(f"Time: {(time.time() - start_time)}:.3f")
        print("Stopping KITT to avoid collision.")
        # Note: keep recording the sensor data to also know stopping behavior
    else:
        motor_command = b'M165\n'

    time.sleep(0.1)

# Close the serial connection
port.close()

# writing data to csv file
script_dir = os.path.dirname(os.path.abspath(__file__))
filename = os.path.join(
    script_dir,
    'MyRecordings',
    f'kitt_distance_data_{motor_command[1:-1].decode()}.csv'
)
with open(filename, 'w', newline='') as file:
    writer = csv.writer(file)
    writer.writerow(['Time', 'Distance_L', 'Distance_R'])
    writer.writerows(data)
print(f"Data recording completed and saved to '{filename}'.")