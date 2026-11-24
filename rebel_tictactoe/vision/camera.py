r"""
rebel_tictactoe.vision.camera — webcams e captura em tempo real.
===============================================================
Projeto independente: não importa rebel_ai.vision. O OpenCV não dá nomes
amigáveis sem bibliotecas do SO, por isso numeramos "Camera N".

A captura corre numa thread; a interface lê sempre o frame mais recente com
`read()`, sem bloquear o Tk.
"""

from __future__ import annotations

import logging
import sys
import threading
import time

import cv2
import numpy as np

from .. import config

log = logging.getLogger(__name__)


def _open_capture(index: int):
    """DSHOW (rápido no Windows) com fallback para o backend por omissão."""
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    if cap.isOpened() and cap.read()[0]:
        return cap
    cap.release()
    return cv2.VideoCapture(index, cv2.CAP_ANY)


def list_available_cameras(max_index: int = config.CAMERA_MAX_INDEX) -> list[dict]:
    """Sonda índices 0..max_index-1; devolve as que respondem a um frame."""
    cameras: list[dict] = []
    for index in range(max_index):
        cap = None
        try:
            cap = _open_capture(index)
            if cap.isOpened():
                ok, _ = cap.read()
                if ok:
                    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                    cameras.append({"index": index, "name": f"Camera {index}",
                                    "resolution": (w, h)})
        except Exception as exc:                      # driver instável
            log.debug("sonda da câmara %d falhou: %s", index, exc)
        finally:
            if cap is not None:
                cap.release()
    return cameras


class CameraError(RuntimeError):
    """Falha ao abrir/ler a webcam."""


class CameraStream:
    """Captura contínua numa thread com frame mais recente partilhado."""

    def __init__(self, index: int,
                 width: int = config.CAMERA_WIDTH,
                 height: int = config.CAMERA_HEIGHT,
                 fps: int = config.CAMERA_FPS) -> None:
        self.index = index
        self.width = width
        self.height = height
        self.fps = fps
        self._cap = None
        self._thread: threading.Thread | None = None
        self._running = False
        self._lock = threading.Lock()
        self._frame: np.ndarray | None = None
        self._error: str | None = None

    # ------------------------------------------------------------------ #
    @property
    def running(self) -> bool:
        return self._running

    @property
    def error(self) -> str | None:
        return self._error

    def start(self) -> None:
        if self._running:
            return
        self._cap = _open_capture(self.index)
        if not self._cap.isOpened():
            self._cap.release()
            raise CameraError(f"não foi possível abrir a câmara {self.index}")
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self._cap.set(cv2.CAP_PROP_FPS, self.fps)
        self.width = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self._running = True
        self._error = None
        self._frame = None
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        log.info("câmara %d ativa a %dx%d", self.index, self.width, self.height)

    def _loop(self) -> None:
        interval = 1.0 / max(1, self.fps)
        while self._running:
            t0 = time.monotonic()
            ok, frame = self._cap.read()
            if not ok or frame is None:
                self._error = "falha na leitura da câmara"
                time.sleep(0.1)
                continue
            with self._lock:
                self._frame = frame
            elapsed = time.monotonic() - t0
            if elapsed < interval:
                time.sleep(interval - elapsed)

    def read(self) -> np.ndarray | None:
        """Cópia do frame mais recente (ou None enquanto não houver)."""
        with self._lock:
            return None if self._frame is None else self._frame.copy()

    def stop(self) -> None:
        self._running = False
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)
        self._thread = None
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None
        self._frame = None
        log.info("câmara %d parada", self.index)

    def __enter__(self) -> "CameraStream":
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()


__all__ = ["CameraStream", "CameraError", "list_available_cameras"]
