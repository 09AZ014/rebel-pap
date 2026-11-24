r"""
rebel_tictactoe.vision.piece_detection — reconhecer X, O e vazio.
===============================================================
Pensado para peças REAIS e iluminação fraca/irregular (sem YOLO):

1. recorte da margem da célula (remove as linhas da grelha);
2. normalização de iluminação com CLAHE (sombras/vignetting);
3. Otsu adaptativo com escolha automática da polaridade: o "traço" é a
   classe minoritária, pelo que funciona com tabuleiro claro + peças escuras
   e com tabuleiro escuro + peças claras;
4. maior componente ligada (ignora ruído e restos das linhas);
5. guardas de qualidade: contraste baixo, cobertura enorme (limiar falhou)
   ou componente a ocupar a célula inteira (gradiente) => leitura INCERTA;
6. normalização por centróide + bounding box: peças deslocadas, rodadas ou
   com tamanhos diferentes ficam centradas e à mesma escala;
7. assinatura espacial:
     X -> centro, cantos e diagonais ocupados;
     O -> anel ocupado e centro vazio;
   a confiança cresce com a margem entre as duas assinaturas.

Abaixo de CONFIDENCE_THRESHOLD a deteção NÃO deve ser aceite como jogada.
"""

from __future__ import annotations

import cv2
import numpy as np

from .. import config

N = config.CELL_CLASSIFY_SIZE
TARGET = config.PIECE_TARGET_SIZE

_YY, _XX = np.mgrid[0:N, 0:N].astype(np.float32)
_DIST = np.hypot(_XX - (N - 1) / 2.0, _YY - (N - 1) / 2.0)
_CENTER_MASK = _DIST <= 13
_RING_MASK = (_DIST >= 30) & (_DIST <= 44)
_CORNER_MASK = np.zeros((N, N), dtype=bool)
_CORNER_MASK[:20, :20] = True
_CORNER_MASK[:20, -20:] = True
_CORNER_MASK[-20:, :20] = True
_CORNER_MASK[-20:, -20:] = True
_DIAG_MASK = ((np.abs(_XX - _YY) <= 3.5)
              | (np.abs((_XX + _YY) - (N - 1)) <= 3.5))


def _occupancy(mask: np.ndarray, region: np.ndarray) -> float:
    total = int(np.count_nonzero(region))
    if total == 0:
        return 0.0
    return float(np.count_nonzero(mask[region])) / float(total)


def _gray(cell_bgr: np.ndarray) -> np.ndarray:
    h, w = cell_bgr.shape[:2]
    margin = int(0.06 * min(h, w))
    if margin > 0 and h > 2 * margin and w > 2 * margin:
        cell_bgr = cell_bgr[margin:h - margin, margin:w - margin]
    gray = cv2.cvtColor(cell_bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, (N, N), interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(gray, (5, 5), 0)


def _piece_mask(gray: np.ndarray) -> tuple[np.ndarray, float]:
    """Máscara da maior componente ligada + fração de cobertura."""
    # Normalização de iluminação: divide pela média local (kernel grande),
    # removendo gradientes/sombras fortes antes de qualquer limiar.
    background = cv2.GaussianBlur(gray, (0, 0), sigmaX=max(4.0, N * 0.22))
    normalized = cv2.divide(gray, background + 1, scale=128.0)
    normalized = np.clip(normalized, 0, 255).astype(np.uint8)

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    equalized = clahe.apply(normalized)

    threshold, binary = cv2.threshold(
        equalized, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    fraction = float(np.count_nonzero(binary)) / float(binary.size)
    if fraction > 0.5:          # "traço" é a classe minoritária
        binary = cv2.bitwise_not(binary)

    kernel = np.ones((3, 3), np.uint8)
    mask = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))

    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    if count <= 1:
        return np.zeros((N, N), np.uint8), 0.0

    idx = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    area = int(stats[idx, cv2.CC_STAT_AREA])
    width = int(stats[idx, cv2.CC_STAT_WIDTH])
    height = int(stats[idx, cv2.CC_STAT_HEIGHT])
    piece = np.where(labels == idx, 255, 0).astype(np.uint8)

    # ---- guardas contra fundo/gradiente em vez de peça -----------------
    if (width >= 0.98 * N and height >= 0.98 * N
            and area / (N * N) > 0.30):
        return np.zeros((N, N), np.uint8), 0.0
    borders = (int(np.count_nonzero(piece[0, :])) > 2,
               int(np.count_nonzero(piece[-1, :])) > 2,
               int(np.count_nonzero(piece[:, 0])) > 2,
               int(np.count_nonzero(piece[:, -1])) > 2)
    border_pixels = (int(np.count_nonzero(piece[0, :]))
                     + int(np.count_nonzero(piece[-1, :]))
                     + int(np.count_nonzero(piece[:, 0]))
                     + int(np.count_nonzero(piece[:, -1])))
    if sum(borders) >= 2 or border_pixels > 0.08 * max(area, 1):
        return np.zeros((N, N), np.uint8), 0.0

    # Um traço de X/O é fino; uma região de fundo é "grossa".
    distance = cv2.distanceTransform(piece, cv2.DIST_L2, 5)
    thickness_ratio = float(distance.max()) / float(max(width, height))
    if thickness_ratio > 0.18:
        return np.zeros((N, N), np.uint8), 0.0

    return piece, area / float(N * N)


def _normalize(piece: np.ndarray) -> np.ndarray:
    """Centra no centro de massa e escala o bbox para TARGET px."""
    ys, xs = np.nonzero(piece)
    if len(xs) == 0:
        return piece
    cx, cy = float(xs.mean()), float(ys.mean())
    bw = int(xs.max() - xs.min() + 1)
    bh = int(ys.max() - ys.min() + 1)
    scale = TARGET / float(max(bw, bh))
    scale = float(np.clip(scale, 0.6, 2.2))
    matrix = np.array(
        [[scale, 0.0, (N - 1) / 2.0 - scale * cx],
         [0.0, scale, (N - 1) / 2.0 - scale * cy]], dtype=np.float32)
    return cv2.warpAffine(piece, matrix, (N, N),
                          flags=cv2.INTER_NEAREST,
                          borderValue=0)


def _scores(mask: np.ndarray) -> dict[str, float]:
    """Assinaturas espaciais usadas na decisão (expostas para diagnóstico)."""
    center = _occupancy(mask, _CENTER_MASK)
    ring = _occupancy(mask, _RING_MASK)
    corner = _occupancy(mask, _CORNER_MASK)
    diagonal = _occupancy(mask, _DIAG_MASK)
    return {
        "center": center,
        "ring": ring,
        "corner": corner,
        "diagonal": diagonal,
        # X: cruza o centro, ocupa os cantos e as diagonais.
        "x_score": 0.55 * center + 0.25 * corner + 0.20 * diagonal,
        # O: anel ocupado; centro vazio é bónus pequeno.
        "o_score": 0.85 * ring + 0.15 * max(0.0, 1.0 - 2.0 * center),
    }


def classify_cell(cell_bgr: np.ndarray) -> tuple[str | None, float]:
    """Devolve (símbolo, confiança): ('X'|'O'|None, 0..1)."""
    if cell_bgr is None or cell_bgr.size == 0:
        return None, 0.0

    gray = _gray(cell_bgr)
    contrast = float(gray.std())
    if contrast < config.MIN_CONTRAST:
        # Superfície uniforme clara = célula vazia com confiança; superfície
        # uniforme escura = exposição insuficiente (não se adivinha).
        if float(gray.mean()) >= 180.0:
            return None, 0.95
        return None, 0.3

    piece, coverage = _piece_mask(gray)
    if coverage < config.MIN_PIECE_COVERAGE:
        return None, 0.92         # célula vazia
    if coverage > config.MAX_PIECE_COVERAGE:
        return None, 0.3          # limiar falhou (fundo escuro/gradiente)

    mask = _normalize(piece) > 0
    scores = _scores(mask)
    center = scores["center"]
    ring = scores["ring"]
    x_score = scores["x_score"]
    o_score = scores["o_score"]

    if x_score + o_score < 0.08:
        return None, 0.7          # sem assinatura espacial de peça

    symbol = "X" if x_score >= o_score else "O"
    high, low = max(x_score, o_score), min(x_score, o_score)
    margin = (high - low) / (high + low + 1e-9)
    confidence = 0.5 + 0.5 * min(1.0, margin * 3.0)

    # Sanidade geométrica: X tem de tocar o centro; O tem de ter anel.
    if symbol == "X" and center < 0.15:
        confidence = min(confidence, 0.55)
    if symbol == "O" and ring < 0.10:
        confidence = min(confidence, 0.45)

    return symbol, round(confidence, 3)


def predict_cells(cells: list[np.ndarray]) -> list[dict]:
    """Classifica 9 células -> lista com symbol/confidence/valid."""
    result: list[dict] = []
    for index, cell in enumerate(cells):
        symbol, confidence = classify_cell(cell)
        result.append({
            "index": index,
            "symbol": symbol,
            "confidence": confidence,
            "valid": confidence >= config.CONFIDENCE_THRESHOLD,
        })
    return result


__all__ = ["classify_cell", "predict_cells"]
