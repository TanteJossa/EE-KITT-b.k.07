import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

motor_speed_value = 165

# Load recorded data
csv_filename = f'Code/MyRecordings/kitt_distance_data_{motor_speed_value}.csv'
data = pd.read_csv(csv_filename)

# --------------------------------
# 1. Plot original sensor readings
# --------------------------------

plt.figure(figsize=(10, 5))
plt.plot(data['Time'], data['Distance_L'], '.', label='Left sensor')
plt.plot(data['Time'], data['Distance_R'], '.', label='Right sensor')
plt.xlabel('Time (s)')
plt.ylabel('Distance (cm)')
plt.title('Raw Distance Measurements')
plt.grid(True)
plt.legend()
plt.show()


# --------------------------------
# 2. Merge L and R measurements
# --------------------------------

merged_data = []

for index, row in data.iterrows():

    time_stamp = row['Time']

    # Add valid left sensor measurement
    # A missing reading on one side still leaves us with a sample from the other side.
    if pd.notna(row['Distance_L']):
        merged_data.append([time_stamp, row['Distance_L']])

    # Add valid right sensor measurement
    if pd.notna(row['Distance_R']):
        merged_data.append([time_stamp, row['Distance_R']])


# Create DataFrame
merged_df = pd.DataFrame(
    merged_data,
    columns=['Time', 'Distance']
)

# Sort by time and remove duplicate timestamps
# Left and right readings can have the same timestamp. A stable sort keeps their
# original order when the times tie.
merged_df = merged_df.sort_values('Time', kind='stable')
merged_df = merged_df.drop_duplicates(
    subset='Time',
    keep='first'
).reset_index(drop=True)


# --------------------------------
# 3. Calculate velocity
# --------------------------------

# Negative sign because distance decreases when KITT moves forward
merged_df['Velocity'] = (
    -merged_df['Distance'].diff() /
    merged_df['Time'].diff()
)

# Calculate midpoint of time intervals
merged_df['Velocity_Time'] = (
    merged_df['Time'] -
    merged_df['Time'].diff() / 2
)


# --------------------------------
# 4. Smooth velocity
# --------------------------------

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


# --------------------------------
# 5. Plot merged distance
# --------------------------------

plt.figure(figsize=(10, 5))

plt.plot(
    merged_df['Time'],
    merged_df['Distance'],
    label='Merged Distance'
)

plt.xlabel('Time (s)')
plt.ylabel('Distance (cm)')
plt.title('Merged Distance Over Time')
plt.grid(True)
plt.legend()
plt.show()


# --------------------------------
# 6. Plot velocity
# --------------------------------

velocity_df = merged_df.dropna(
    subset=['Velocity', 'Velocity_Time']
)

plt.figure(figsize=(10, 5))

# Original velocity
plt.plot(
    velocity_df['Velocity_Time'],
    velocity_df['Velocity'],
    alpha=0.3,
    label='Raw Velocity'
)

# Smoothed velocity
plt.plot(
    velocity_df['Velocity_Time'],
    velocity_df['Velocity_Smooth'],
    linewidth=2,
    label='Smoothed Velocity'
)

plt.xlabel('Time (s)')
plt.ylabel('Velocity (cm/s)')
plt.title('KITT Velocity Over Time')
plt.grid(True)
plt.legend()
plt.show()