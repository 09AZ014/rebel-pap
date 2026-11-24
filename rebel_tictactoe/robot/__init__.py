r"""Pacote robô: controlador CRI, calibração e movimento."""
from .calibration import BoardCalibration, CalibrationError
from .motion import MotionPlanner, MotionResult
from .robot_controller import RobotController, RobotError, RobotMotionTimeout

__all__ = ["BoardCalibration", "CalibrationError", "MotionPlanner",
           "MotionResult", "RobotController", "RobotError", "RobotMotionTimeout"]
