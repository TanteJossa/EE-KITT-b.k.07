import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
motor_speed_value = 165  # Use the same motor speed as during recording

# Load the recorded data from the CSV file
csv_filename = f'Code/MyRecordings/kitt_distance_data_{motor_speed_value}.csv'
data = pd.read_csv(csv_filename)
print(data)
print(type(data))

# TODO: Remove duplicate time stamps and merge L and R data
# Create a new DataFrame to hold your processed data
time = data.iloc[:, 0]
print(time)
merged_data = []
avg_data = []
min_data = []
max_data = []
for i in range(len(data.iloc[:, 1])):
    avg_data.append((data.iloc[i, 1] + data.iloc[i, 2])/2)
    min_data.append(min(data.iloc[i, 1], data.iloc[i, 2]))
    max_data.append(max(data.iloc[i, 1], data.iloc[i, 2]))
print(avg_data)
print(min_data)
print(max_data)

# Iterate over the data
for index, row in data.iterrows():
    # Extract time and distances
    time_stamp = row['Time']
    dist_L = row['Distance_L']
    dist_R = row['Distance_R']


    # TODO: Decide which distance to use or how to merge them
    distance = (dist_R + dist_L) / 2

    merged_data.append([time_stamp, distance])

# Convert merged data to DataFrame
merged_df = pd.DataFrame(merged_data, columns=['Time', 'Distance'])
# 
# TODO: calculate velocity (change in distance over change in time)
#merged_df['Velocity'] = np.gradient(merged_df['Distance'], merged_df['Time'])
# The distance to the wall drops as the car moves forward, so we flip the sign.
# Pandas diff compares each row with the one before it. The first velocity is missing
# because there is no earlier time to compare with.
merged_df['Velocity'] = (
    -merged_df['Distance'].diff() /
    merged_df['Time'].diff()
)
# First remove extreme spikes using a rolling median
merged_df['Velocity_Median'] = (
    merged_df['Velocity']
    .rolling(window=5, center=True, min_periods=1)
    .median()
)

# Then smooth the result using a moving average
merged_df['Velocity_Smooth'] = (
    merged_df['Velocity_Median']
    .rolling(window=7, center=True, min_periods=1)
    .mean()
)


# Note: Use a negative sign because distance to the wall decreases as KITT moves forward

# Calculate the time corresponding to each velocity estimate
# It's common to use the midpoint of the time intervals
merged_df['Velocity_Time'] = merged_df['Time'] - merged_df['Time'].diff() / 2

# Plotting Velocity
plt.figure()
plt.plot(merged_df['Velocity_Time'], merged_df['Velocity_Smooth'], label='Velocity (cm/s)')
plt.xlabel('Time (s)')
plt.ylabel('Velocity (cm/s)')
plt.title('Velocity of KITT Over Time')
plt.grid(True)
plt.legend()
plt.show()



# Plotting Distance
plt.figure()
plt.plot(merged_df['Time'], merged_df['Distance'], label='Distance to Wall')
plt.xlabel('Time (s)')
plt.ylabel('Distance (cm)')
plt.title('Distance to Wall Over Time Right')
plt.grid(True)
plt.legend()
plt.show()

