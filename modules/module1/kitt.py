import re
import time

from serial import Serial


class KITT:
    """Send commands to KITT over its serial connection."""

    def __init__(
        self,
        comport,
        beacon_carrier_frequency,
        beacon_bit_frequency,
        beacon_repetition_count,
        beacon_code,
    ):
        self.BEACON_CARRIER_FREQUENCY = beacon_carrier_frequency
        self.BEACON_BIT_FREQUENCY = beacon_bit_frequency
        self.BEACON_REPETITION_COUNT = beacon_repetition_count
        self.BEACON_CODE = beacon_code

        self.port = Serial(comport, 115200, rtscts=True)
        time.sleep(0.1)  # Wait for the serial to open
        print(f"Serial port {self.port.port} opened")

    def read_battery(self):
        self.port.write(b'Sv\n')
        raw = self.port.read_until(b'\x04').decode('utf-8', errors='ignore')
        match = re.search(r'VBATT\s*([0-9]+(?:\.[0-9]+)?)', raw)
        if match:
            return float(match.group(1))
        return None

    def configure_beacon(self):
        F = self.BEACON_CARRIER_FREQUENCY
        # The beacon expects the frequency as two bytes, even when the number would fit in one.
        F = F.to_bytes(2, byteorder="big")
        B = self.BEACON_BIT_FREQUENCY
        B = B.to_bytes(2, byteorder="big")
        R = self.BEACON_REPETITION_COUNT
        R = R.to_bytes(2, byteorder="big")
        C = self.BEACON_CODE
        C = C.to_bytes(4, byteorder="big")
        # Each beacon setting is a binary message. The first byte selects the setting,
        # the next bytes carry the value, and a newline ends it.
        self.port.write(b'F' + F + b'\n')    # carrier frequency
        self.port.write(b'B' + B + b'\n')    # bit frequency
        self.port.write(b'R' + R + b'\n')    # repetition count
        self.port.write(b'C' + C + b'\n')   # code
        self.port.flush()

    def send_command(self, command):
        # Send the command string over the serial connection
        self.port.write(command.encode())
        pass

    def set_speed(self, speed):
        # Send the motor speed command using send_command
        command = f"M{speed}\n"  # f-string plaatst speed in de string
        self.port.write(command.encode('ascii'))
        # Use the format 'M<speed>\n'
        pass

    def set_angle(self, angle):
        # Send the steering angle command using send_command
        command = f"D{angle}\n"  # f-string plaatst speed in de string
        self.port.write(command.encode('ascii'))
        # Use the format 'D<angle>\n'
        pass

    def stop(self):
        # Stop the car by setting speed and angle to neutral (150)
        self.set_speed(150)
        self.set_angle(150)
        # Call set_speed and set_angle with 150
        pass

    def start_beacon(self):
        # Send commands to start the beacon
        # Use the command 'A1\n'
        self.port.write(b'A1\n')  # Turn beacon on
        self.port.flush()
        pass

    def stop_beacon(self):
        # Send commands to stop the beacon
        # Use the command 'A0\n'
        self.port.write(b'A0\n')  # Turn beacon off
        self.port.flush()
        pass

    def close(self):
        # Close the serial connection
        self.port.close()
        pass
