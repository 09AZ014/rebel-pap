r"""
rebel_ai.vision.objects — estruturas de dados da visão.
=======================================================
Único ficheiro que o futuro planeador do ReBeL precisa de importar para
consumir deteções (junto com calibration.py). Sem OpenCV, sem ultralytics —
dependências mínimas de propósito.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class BBox:
    """Caixa em píxeis da imagem; x1/y1 = canto sup. esq., x2/y2 = inf. dir."""
    x1: int
    y1: int
    x2: int
    y2: int

    @property
    def width(self) -> int:
        return self.x2 - self.x1

    @property
    def height(self) -> int:
        return self.y2 - self.y1

    @property
    def center(self) -> tuple[int, int]:
        return ((self.x1 + self.x2) // 2, (self.y1 + self.y2) // 2)

    @property
    def area(self) -> int:
        return max(0, self.width) * max(0, self.height)

    def clamped(self, width: int, height: int) -> "BBox":
        """Cópida da caixa recortada aos limites da imagem (0..width/height)."""
        return BBox(
            x1=max(0, int(self.x1)),
            y1=max(0, int(self.y1)),
            x2=min(int(width), int(self.x2)),
            y2=min(int(height), int(self.y2)),
        )


@dataclass
class DetectedObject:
    """Objeto detetado num frame, já com ID de tracking e cor."""
    id: int
    cls: str                  # classe COCO, ex. "bottle"
    color: str                # ex. "vermelho"
    confidence: float
    bbox: BBox
    robot_x: Optional[float] = None
    robot_y: Optional[float] = None
    robot_z: Optional[float] = None

    @property
    def center_px(self) -> tuple[int, int]:
        return self.bbox.center
