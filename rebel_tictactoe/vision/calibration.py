r"""
rebel_tictactoe.vision.calibration — quatro cantos do tabuleiro na imagem.
========================================================================
O utilizador clica os cantos exteriores na pré-visualização. Guardamos em
data/camera_calibration.json. Sem calibração, o reconhecimento não corre.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .. import config


class CameraCalibrationError(RuntimeError):
    """Cantos em falta ou inválidos."""


@dataclass
class CameraCalibration:
    """Quatro cantos (x, y) em píxeis, ordem: TL, TR, BR, BL."""
    corners: list[tuple[float, float]] = field(default_factory=list)

    # ------------------------------------------------------------------ #
    @property
    def is_calibrated(self) -> bool:
        return len(self.corners) == 4

    def set_corners(self, points: list[tuple[float, float]]) -> None:
        if len(points) != 4:
            raise CameraCalibrationError("são necessários exatamente 4 cantos")
        cleaned: list[tuple[float, float]] = []
        for x, y in points:
            cleaned.append((float(x), float(y)))
        self.corners = cleaned

    def get_corners(self) -> list[tuple[float, float]]:
        if not self.is_calibrated:
            raise CameraCalibrationError(
                "câmara não calibrada — clica os 4 cantos do tabuleiro")
        return list(self.corners)

    # ------------------------------------------------------------------ #
    def save(self, path: str | Path = config.CAMERA_CALIBRATION_FILE) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"corners": [[x, y] for x, y in self.corners]}, indent=2),
            encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: str | Path = config.CAMERA_CALIBRATION_FILE
             ) -> "CameraCalibration":
        path = Path(path)
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            corners = [tuple(map(float, p)) for p in data.get("corners", [])]
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            raise CameraCalibrationError(
                f"calibração de câmara inválida: {path}") from exc
        return cls(corners=corners) if len(corners) == 4 else cls()


__all__ = ["CameraCalibration", "CameraCalibrationError"]
