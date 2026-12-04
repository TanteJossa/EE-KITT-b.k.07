import numpy as np


class KittDynamics:
    def __init__(self, mass, wheelbase, friction_coefficient, motor_force):
        # Physical properties of the car
        self.mass = mass
        self.wheelbase = wheelbase
        self.friction_coefficient = friction_coefficient
        self.motor_force = motor_force

        # Initial state
        self.position = np.array([0.0, 0.0])  # (x, y) position
        self.velocity = 0.0  # initial velocity in m/s
        self.orientation = 0.0  # initial orientation in radians
        self.time = 0.0  # start time in seconds

    def update(self, motor_on, turn_radius, dt):
        # Determine the motor force
        F_motor = self.motor_force if motor_on else 0.0

        # Update the car's state
        self.velocity = self.update_velocity(self.velocity, F_motor, self.mass, self.friction_coefficient, dt)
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
    def update_velocity(velocity, F_motor, mass, friction_coefficient, dt):
        acceleration = (F_motor - friction_coefficient * velocity) / mass
        velocity += acceleration * dt
        return velocity

    @staticmethod
    def update_orientation(orientation, velocity, turn_radius, dt):
        if turn_radius != 0 and not np.isinf(turn_radius):
            omega = velocity / turn_radius
            delta_theta = omega * dt
            orientation += delta_theta
        return orientation

    @staticmethod
    def update_position(position, velocity, orientation, dt):
        position[0] += velocity * np.cos(orientation) * dt  # Update x-coordinate
        position[1] += velocity * np.sin(orientation) * dt  # Update y-coordinate
        return position
