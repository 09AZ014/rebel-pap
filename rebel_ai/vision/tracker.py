r"""
rebel_ai.vision.tracker — IDs estáveis entre frames (CentroidTracker).
=====================================================================
Tracker leve por centróides: sem DeepSORT nem rede neuronal extra. Suficiente
para poucos objetos parados/lentos numa mesa e mantém o pipeline em tempo real.
"""

from __future__ import annotations

import logging
import math

from .objects import DetectedObject

log = logging.getLogger(__name__)


class CentroidTracker:
    """Casa deteções novas com IDs existentes pelo centro mais próximo.

    Regras:
      - casamento só dentro de `max_distance` px entre frames consecutivos;
      - ID sem deteção durante mais de `max_disappeared` frames é removido;
      - um ID pode casar no máximo com UMA deteção (a mais próxima).
    Atualiza `det.id` in-place e devolve a lista (mesma ordem).
    """

    def __init__(self, max_disappeared: int = 15,
                 max_distance: float = 60.0) -> None:
        self.next_id = 0
        self.objects: dict[int, tuple[int, int]] = {}
        self.disappeared: dict[int, int] = {}
        self.max_disappeared = max_disappeared
        self.max_distance = max_distance

    # ------------------------------------------------------------------ #
    def update(self, deteccoes: list[DetectedObject]) -> list[DetectedObject]:
        if not deteccoes:
            self._age_and_forget()
            return deteccoes

        # Ainda não há IDs registados -> tudo novo.
        if not self.objects:
            for d in deteccoes:
                self._register(d)
            return deteccoes

        # Centros das deteções novas e dos IDs existentes.
        input_centroids = [d.bbox.center for d in deteccoes]
        object_ids = list(self.objects.keys())
        existing_centroids = [self.objects[oid] for oid in object_ids]

        # Matriz de distâncias; escolhe o par (detecção, ID) mais próximo
        # globalmente (greedy em ordem de distância, sem repetir pares).
        pairs: list[tuple[float, int, int]] = []          # (dist, i_det, j_id)
        for i, c_in in enumerate(input_centroids):
            for j, oid in enumerate(object_ids):
                c_ex = existing_centroids[j]
                dist = math.hypot(c_in[0] - c_ex[0], c_in[1] - c_ex[1])
                if dist <= self.max_distance:
                    pairs.append((dist, i, j))
        pairs.sort(key=lambda p: p[0])

        matched_dets: set[int] = set()
        matched_ids: set[int] = set()
        for dist, i, j in pairs:
            if i in matched_dets or j in matched_ids:
                continue
            oid = object_ids[j]
            det = deteccoes[i]
            det.id = oid
            self.objects[oid] = deteccoes[i].bbox.center
            self.disappeared[oid] = 0
            matched_dets.add(i)
            matched_ids.add(oid)
            log.debug("objeto %d casado (dist=%.1f)", oid, dist)

        # Deteções sem par -> novo ID.
        for i, det in enumerate(deteccoes):
            if i not in matched_dets:
                self._register(det)

        # IDs sem deteção -> envelhecer/limpar.
        self._age_and_forget(skip=matched_ids)
        return deteccoes

    # ------------------------------------------------------------------ #
    def _register(self, det: DetectedObject) -> None:
        det.id = self.next_id
        self.objects[det.id] = det.bbox.center
        self.disappeared[det.id] = 0
        self.next_id += 1
        log.debug("novo objeto id=%d cls=%s", det.id, det.cls)

    def _age_and_forget(self, skip: set[int] = frozenset()) -> None:
        for oid in list(self.objects.keys()):
            if oid in skip:
                continue
            n = self.disappeared.get(oid, 0) + 1
            self.disappeared[oid] = n
            if n > self.max_disappeared:
                del self.objects[oid]
                del self.disappeared[oid]
                log.debug("objeto %d desapareceu (%d frames)", oid, n)
