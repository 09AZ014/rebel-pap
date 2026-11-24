r"""
rebel_ai.vision.camera — listar e abrir webcams.
================================================
O OpenCV não dá nomes amigáveis ("Logitech...") sem bibliotecas específicas
do SO (pygrabber/DirectShow no Windows). Para a v1 numeramos como
"Camera 0", "Camera 1"... — nome amigável fica como melhoria opcional.
"""

from __future__ import annotations

import logging
import sys
from typing import Optional

import cv2

log = logging.getLogger(__name__)


def _backend() -> int:
    """CAP_DSHOW no Windows abre/fecha câmaras muito mais depressa."""
    return cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY


def _open(index: int) -> "cv2.VideoCapture":
    """Abre tentando CAP_DSHOW (rápido no Windows) e cai para CAP_ANY.
    O OpenCV 5 avisa que DSHOW não suporta abertura por índice — o fallback
    garante que funciona mesmo assim (MSMF por omissão)."""
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    if cap.isOpened() and cap.read()[0]:
        return cap
    cap.release()
    return cv2.VideoCapture(index, cv2.CAP_ANY)


def list_available_cameras(max_index: int = 10) -> list[dict]:
    """Sonda os índices 0..max_index-1 e devolve as que respondem a um frame.

    Nunca levanta exceção: uma câmara ocupada/ausente conta como inexistente.
    """
    cameras: list[dict] = []
    for i in range(max_index):
        cap: Optional[cv2.VideoCapture] = None
        try:
            cap = _open(i)
            if cap.isOpened():
                ok, _ = cap.read()
                if ok:
                    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                    cameras.append(
                        {"index": i, "name": f"Camera {i}", "resolution": (w, h)})
                    log.debug("câmara %d detetada (%dx%d)", i, w, h)
        except Exception as exc:                       # driver instável -> ignorar
            log.debug("sonda da câmara %d falhou: %s", i, exc)
        finally:
            if cap is not None:
                cap.release()
    return cameras


class CameraError(RuntimeError):
    """Abertura/leitura da câmara falhou de forma irrecuperável."""


class Camera:
    """Wrapper fino sobre cv2.VideoCapture com dimensões e release garantidos."""

    def __init__(self, index: int, width: int = 1280, height: int = 720,
                 fps: int = 30) -> None:
        self.index = index
        self.cap = _open(index)
        if not self.cap.isOpened():
            self.cap.release()
            raise CameraError(f"não foi possível abrir a câmara {index}")
        # Pedir resolução/fps (o driver pode ignorar; lemos o que der)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.cap.set(cv2.CAP_PROP_FPS, fps)
        self.width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        log.info("câmara %d aberta a %dx%d", index, self.width, self.height)

    def read(self) -> Optional["cv2.Mat"]:
        """Um frame BGR; None se a leitura falhar (câmara desligada, etc.)."""
        ok, frame = self.cap.read()
        return frame if ok else None

    def release(self) -> None:
        try:
            self.cap.release()
        except Exception:
            pass

    def __enter__(self) -> "Camera":
        return self

    def __exit__(self, *exc) -> None:
        self.release()
