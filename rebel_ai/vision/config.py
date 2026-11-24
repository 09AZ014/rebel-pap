r"""
rebel_ai.vision.config — configuração central da visão.
=======================================================
Valores por defeito num único sítio; a CLI (vision_cli.py) sobrepõe-nos via
argumentos. Nada aqui envia comandos ao robô.

Semelhante ao padrão do rebel_ai.config: valores soltos NUNCA espalhados
pelo código.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Segurança
# ---------------------------------------------------------------------------
# Nesta fase NUNCA mudar para True. Nenhuma função deste módulo envia
# comandos CRI ao ReBeL enquanto isto for False (ver rebel_ai/vision/__init__.py
# e a secção "Segurança" do README da PAP).
ROBOT_ENABLED = False

# Z (mm) assumido para alvos na mesa, usado só quando existe calibração.
# Placeholder: afinar com o valor real medido no simulador (Z_MIN=180 no
# rebel_gestos é o limite de segurança; a superfície da mesa fica acima disso).
Z_MESA = float(os.environ.get("REBEL_Z_MESA", "200.0"))


@dataclass
class VisionConfig:
    """Parâmetros do sistema de visão (todas as sobreposições passam por aqui)."""
    camera_index: int = 0
    width: int = 1280
    height: int = 720
    fps: int = 30
    model: str = "yolov8n.pt"       # nano: leve o suficiente para tempo real em CPU
    confidence_threshold: float = 0.5
    color_detection: bool = True
    tracking_enabled: bool = True
    show_fps: bool = True
    show_labels: bool = True
    no_display: bool = False
    save_output: bool = False
    skip_frames: int = 0            # 0 = processa todos; sobe se o PC for fraco
    debug: bool = False

    # --- derivados/validação -------------------------------------------- #
    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError(f"resolução inválida: {self.width}x{self.height}")
        if not 0.0 < self.confidence_threshold <= 1.0:
            raise ValueError(
                f"confidence_threshold deve estar em (0, 1]: {self.confidence_threshold}")
        if self.skip_frames < 0:
            raise ValueError(f"skip_frames não pode ser negativo: {self.skip_frames}")
