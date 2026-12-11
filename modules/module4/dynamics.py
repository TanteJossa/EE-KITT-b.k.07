import numpy as np


class KittDynamics:
    def __init__(self, mass, wheelbase, friction_coefficient, motor_force, rolling_friction=0.0,
                 t_delay_start=0.45, t_delay_stop=0.40):
        # Physical properties of the car
        self.mass = mass
        self.wheelbase = wheelbase
        self.friction_coefficient = friction_coefficient
        self.motor_force = motor_force
        self.rolling_friction = rolling_friction #extra variable to account for constant rolling friction that is independent of speed
        self.t_delay_start = t_delay_start
        self.t_delay_stop = t_delay_stop

        # Initial state
        self.position = np.array([0.0, 0.0])  # (x, y) position
        self.velocity = 0.0  # initial velocity in m/s
        self.orientation = 0.0  # initial orientation in radians
        self.time = 0.0  # start time in seconds
        self.active_motor = 0       # Effective command: -1 reverse, 0 coast, 1 forward
        self.target_motor = 0       # Latest command sent
        self.switch_time = 0.0      # Time when the new command takes effect

    def update(self, motor_on, turn_radius, dt):
        # Accept a bool for compatibility and -1, 0, 1 for reverse, coast, forward.
        command = int(motor_on)
        if command not in (-1, 0, 1):
            raise ValueError("Motor command must be -1, 0, or 1.")
        # If command changed, schedule when it will take effect
        if command != self.target_motor:
            self.target_motor = command
            if command:
                self.switch_time = self.time + self.t_delay_start
            else:
                self.switch_time = self.time + self.t_delay_stop

        # Only switch once the delay has passed
        if self.time >= self.switch_time - 1e-9:
            self.active_motor = self.target_motor

        # A negative command drives the motor in reverse.
        F_motor = self.motor_force * self.active_motor

        # Update the car's state
        self.velocity = self.update_velocity(self.velocity, F_motor, self.mass, self.friction_coefficient, dt, rolling_friction=self.rolling_friction)
        self.orientation = self.update_orientation(self.orientation, self.velocity, turn_radius, dt)
        self.position = self.update_position(self.position, self.velocity, self.orientation, dt)

        # Update time
        self.time += dt

    def get_state(self):
        return {
            'position': self.position,
            'velocity': self.velocity,
            'orientation': self.orientation,
            'time': self.time
        }

    @staticmethod
    def update_velocity(velocity, F_motor, mass, friction_coefficient, dt, rolling_friction=0.0):
        # Friction opposes the current motion, also when the car reverses.
        friction = -friction_coefficient * velocity
        if velocity:
            friction -= rolling_friction * np.sign(velocity)
        acceleration = (F_motor + friction) / mass
        new_velocity = velocity + acceleration * dt

        # Without motor force, friction must not push the car backwards.
        if F_motor == 0.0 and velocity * new_velocity < 0.0:
            new_velocity = 0.0
        # Keep the state a plain float so the server can send JSON.
        return float(new_velocity)

    @staticmethod
    def update_orientation(orientation, velocity, turn_radius, dt):
        # An infinite radius represents straight driving, so the heading stays the same
        # during this step.
        if turn_radius != 0 and not np.isinf(turn_radius):
            # A tighter turn changes the heading faster at the same speed.
            omega = velocity / turn_radius
            delta_theta = omega * dt
            orientation += delta_theta
        return orientation

    @staticmethod
    def update_position(position, velocity, orientation, dt):
        position[0] += velocity * np.cos(orientation) * dt  # Update x-coordinate
        position[1] += velocity * np.sin(orientation) * dt  # Update y-coordinate
        return position
