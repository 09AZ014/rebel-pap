r"""
rebel_ai.vision.detector — deteção de objetos (Ultralytics YOLOv8).
===================================================================
Import do ultralytics é tardio: os testes e o tracker não precisam dele
(usam mocks), e o arranque falha só quando o modo real de deteção é usado.
Modelo configurável via VisionConfig.model (yolov8n.pt por omissão).
"""

from __future__ import annotations

import logging

from .config import VisionConfig
from .objects import BBox, DetectedObject

log = logging.getLogger(__name__)


class ModelLoadError(RuntimeError):
    """O modelo YOLO não pôde ser carregado/pesquisado."""


class ObjectDetector:
    """Envolve um modelo YOLO; devolve DetectedObject (sem id — o tracker põe)."""

    def __init__(self, config: VisionConfig) -> None:
        self.config = config
        self.model = self._load_model(config.model)

    # ------------------------------------------------------------------ #
    def _load_model(self, name: str):
        try:
            from ultralytics import YOLO  # import tardio (ver docstring)
        except ImportError as exc:
            raise ModelLoadError(
                "ultralytics não instalado — executa: pip install ultralytics") from exc
        try:
            model = YOLO(name)
        except Exception as exc:
            raise ModelLoadError(
                f"modelo '{name}' não disponível (1.ª execução descarrega-o "
                f"da internet — verifica a ligação): {exc}") from exc
        log.info("modelo YOLO carregado: %s", name)
        return model

    # ------------------------------------------------------------------ #
    def detect(self, frame) -> list[DetectedObject]:
        """Corre a inferência num frame BGR e devolve deteções acima do limiar."""
        results = self.model.predict(
            frame, conf=self.config.confidence_threshold, verbose=False)
        out: list[DetectedObject] = []
        for r in results:
            names = r.names  # {id_classe: nome}
            for box in r.boxes:
                cls_id = int(box.cls[0])
                x1, y1, x2, y2 = (int(v) for v in box.xyxy[0])
                out.append(DetectedObject(
                    id=-1,                                  # tracker atribui
                    cls=str(names.get(cls_id, cls_id)),
                    color="desconhecida",                   # color.py preenche
                    confidence=float(box.conf[0]),
                    bbox=BBox(x1=x1, y1=y1, x2=x2, y2=y2),
                ))
        return out
