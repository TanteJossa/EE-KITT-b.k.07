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
        self.active_motor = False   # What the car is actually doing right now
        self.target_motor = False   # Latest command sent
        self.switch_time = 0.0      # Time when the new command takes effect

    def update(self, motor_on, turn_radius, dt):
        # If command changed, schedule when it will take effect
        if motor_on != self.target_motor:
            self.target_motor = motor_on
            if motor_on:
                self.switch_time = self.time + self.t_delay_start
            else:
                self.switch_time = self.time + self.t_delay_stop

        # Only switch once the delay has passed
        if self.time >= self.switch_time - 1e-9:
            self.active_motor = self.target_motor

        # Determine the motor force
        F_motor = self.motor_force if self.active_motor else 0.0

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
        acceleration = (F_motor - friction_coefficient * velocity - rolling_friction) / mass
        velocity += acceleration * dt

        # Don't let rolling friction make the car roll backwards
        if velocity < 0.0:
            velocity = 0.0
        return velocity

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
