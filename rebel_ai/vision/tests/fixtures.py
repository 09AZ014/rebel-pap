r"""
rebel_ai.vision.tests.fixtures — imagens sintéticas determinísticas.
====================================================================
Retângulos de cor sólida sobre fundo neutro, gerados por código: os testes
não dependem de internet nem de fotos com direitos de autor.
"""

from __future__ import annotations

import cv2
import numpy as np

# Fundo cinzento claro (~200,200,200) -> não colide com "branco"/"cinzento"
# nas faixas HSV usadas em color.py (S<=30 e V>=200 é branco; V 40..200 é
# cinzento; V=200 fica no limite — por isso usamos 200 e contamos com o
# limiar MIN_COLOR_FRACTION para ignorar o fundo no bbox do objeto).


def imagem_sinetica(cor_bgr: tuple[int, int, int], w: int = 640, h: int = 480,
                    x1: int = 200, y1: int = 150, x2: int = 440,
                    y2: int = 330) -> np.ndarray:
    """Fundo cinzento + retângulo sólido da cor pedida (determinístico)."""
    img = np.full((h, w, 3), 200, dtype=np.uint8)
    cv2.rectangle(img, (x1, y1), (x2, y2), cor_bgr, -1)
    return img


# nome alternativo (alias) para uso nos testes
imagem_sintetica = imagem_sinetica


def bbox_padrao(x1: int = 200, y1: int = 150, x2: int = 440,
                y2: int = 330) -> tuple[int, int, int, int]:
    return (x1, y1, x2, y2)


# Cores BGR de teste (correspondem às faixas HSV de color.py)
CORES_TESTE: dict[str, tuple[int, int, int]] = {
    "vermelho": (0, 0, 255),
    "verde":    (0, 255, 0),
    "azul":     (255, 0, 0),
    "amarelo":  (0, 255, 255),
    "branco":   (255, 255, 255),
    "preto":    (0, 0, 0),
}
