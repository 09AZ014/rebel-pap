r"""
rebel_ai.vision — visão computacional para o ReBeL (fase 1: sem robô).
======================================================================
Deteção YOLOv8 + cor HSV + tracking por centróides + calibração de homografia.
Pipeline: camera -> detector -> color -> tracker -> (calibração) -> alvos.

SEGURANÇA: ROBOT_ENABLED=False em config.py. Nenhuma função daqui envia
comandos CRI ao ReBeL. O futuro planeador importa apenas:
    from rebel_ai.vision.objects import DetectedObject, BBox
    from rebel_ai.vision.calibration import CameraCalibration, get_object_target
"""

from rebel_ai.vision.calibration import CameraCalibration, get_object_target
from rebel_ai.vision.camera import Camera, CameraError, list_available_cameras
from rebel_ai.vision.color import COLOR_RANGES_HSV, detect_color
from rebel_ai.vision.config import ROBOT_ENABLED, VisionConfig, Z_MESA
from rebel_ai.vision.detector import ModelLoadError, ObjectDetector
from rebel_ai.vision.objects import BBox, DetectedObject
from rebel_ai.vision.tracker import CentroidTracker
from rebel_ai.vision.vision_system import VisionSystem

__all__ = [
    "BBox", "DetectedObject", "VisionConfig", "ROBOT_ENABLED", "Z_MESA",
    "Camera", "CameraError", "list_available_cameras",
    "COLOR_RANGES_HSV", "detect_color",
    "CentroidTracker", "ObjectDetector", "ModelLoadError",
    "CameraCalibration", "get_object_target", "VisionSystem",
]
