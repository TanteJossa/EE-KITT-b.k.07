from serial import Serial

class KITT:
    def __init__(self, comport, baudrate=115200):
        # Initialize the serial connection
        self.port = Serial(comport, baudrate, rtscts=True)
        #comport = 'COM4'
        print(f"Serial port {self.port.port} opened")
        # Initialize beacon parameters here using send_command
        # Set carrier frequency, bit frequency, repetition count, and code pattern
        F = 1000 #was 10000
        F = F.to_bytes(2, byteorder="big")
        B = 10 #was 5000
        B = B.to_bytes(2, byteorder="big")
        R = 100 #was 2500
        R = R.to_bytes(2, byteorder="big")
        C = 1  #maximum = 4294967295
        # The beacon code takes four bytes on the wire, even for a small code.
        C = C.to_bytes(4, byteorder="big")

        self.port.write(b'F' + F + b'\n')    # carrier frequency
        self.port.write(b'B' + B + b'\n')    # bit frequency
        self.port.write(b'R' + R + b'\n')    # repetition count
        self.port.write(b'C' + C + b'\n')   # code
        self.port.flush()
        pass  # Replace with actual initialization code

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
        kitt.set_speed(150)
        kitt.set_angle(150)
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


def wasd_control(kitt):
    print("Control the car with w (forward), s (backward), a (left), d (right), e (start beacon), r (stop beacon), and q (to exit).")

    car_speed = 150     # Neutral speed
    car_steering = 150  # Neutral steering

    try:
        while True:
            # Read input from the user
            command = input("Enter command: ").lower()

            # TODO: depending on the command, adjust the car speed, steering 
	    # angle, or start/stop the beacon variable
            match command:
                case "w":
                    car_speed = 165
                    car_steering = 150
                case "a":
                    car_steering = 200
                case "s":
                    car_speed = 135
                    car_steering = 150
                case "d":
                    car_steering = 100
                case "q":               # Quit
                    break
                case "e":
                    kitt.start_beacon()
                case "r":
                    kitt.stop_beacon()



            # Ensure speed and steering values are within valid ranges
            car_speed = min(max(car_speed, 135), 165)
            car_steering = min(max(car_steering, 100), 200)

            # Send the speed and angle to KITT
            kitt.set_speed(car_speed)
            kitt.set_angle(car_steering)

    except Exception as e:
        # Handle any exceptions
        print(f"An error occurred: {e}")
    finally:		# arrive here after a "break" in the "try" block
        # Ensure the car is stopped and serial connection is closed
        kitt.stop()
        kitt.close()



if __name__ == "__main__":
    # Create an instance of KITT with the correct serial port
    # Replace comport with a string containing your actual comport
    kitt = KITT('COM4')  # Replace with the actual port

    # Start the control function
    wasd_control(kitt)