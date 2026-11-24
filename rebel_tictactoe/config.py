r"""
rebel_tictactoe.config — configuração central do projeto.
==========================================================
Todos os caminhos, limites e flag de segurança num único sítio.
NÃO altera nenhum ficheiro dos projetos existentes.
"""

from __future__ import annotations

import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Caminhos
# ---------------------------------------------------------------------------
PACKAGE_DIR = Path(__file__).resolve().parent
DATA_DIR = PACKAGE_DIR / "data"
ROBOT_CALIBRATION_FILE = DATA_DIR / "calibration.json"
CAMERA_CALIBRATION_FILE = DATA_DIR / "camera_calibration.json"

# ---------------------------------------------------------------------------
# Segurança (defaults deliberadamente fechados)
# ---------------------------------------------------------------------------
SIMULATION = True          # True: apenas iRC local em modo simulação
ROBOT_ENABLED = False      # False: nenhum movimento é enviado até ser ativado

HOST = os.environ.get("REBEL_TTT_HOST", "127.0.0.1")
PORT = int(os.environ.get("REBEL_TTT_PORT", "3921"))

ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
ALLOWED_PORT = 3921

# Limite de segurança do TCP (mm), alinhado com o rebel_gestos.py existente
Z_MIN = 180.0

# Limites articulares confirmados no log do controlador
JOINT_LIMITS: dict[str, tuple[float, float]] = {
    "A1": (-179.0, 179.0),
    "A2": (-80.0, 140.0),
    "A3": (-80.0, 140.0),
    "A4": (-179.0, 179.0),
    "A5": (-95.0, 95.0),
    "A6": (-179.0, 179.0),
}

# Limites cartesianos configuráveis (mm) — valores conservadores iniciais,
# a ajustar ao espaço de trabalho real; NÃO são posições de casas.
XYZ_LIMITS: dict[str, tuple[float, float]] = {
    "x": (0.0, 700.0),
    "y": (-500.0, 500.0),
    "z": (Z_MIN, 800.0),
}

ORIENTATION_LIMITS: dict[str, tuple[float, float]] = {
    "a": (-180.0, 180.0),
    "b": (-180.0, 180.0),
    "c": (-180.0, 180.0),
}

MAX_VELOCITY = 60.0        # mm/s (movimentos de apontar/colocar; conservador)
MIN_VELOCITY = 1.0

# ---------------------------------------------------------------------------
# Garra (saída digital do iRC)
# ---------------------------------------------------------------------------
# None = não configurada -> qualquer colocação é recusada. Configurável no
# diálogo de calibração (data/calibration.json) ou por variável de ambiente.
try:
    GRIPPER_DOUT: int | None = (int(os.environ["REBEL_TTT_GRIPPER_DOUT"])
                                if "REBEL_TTT_GRIPPER_DOUT" in os.environ else None)
except ValueError:
    GRIPPER_DOUT = None
GRIPPER_OPEN_STATE = False     # nível DOUT que abre a garra
GRIPPER_CLOSE_STATE = True     # nível DOUT que fecha a garra
GRIPPER_SETTLE = 0.6           # s de espera após abrir/fechar
DOUT_MAX = 63                  # índice máximo de DOUT aceite
MOVE_TIMEOUT = 45.0        # s por movimento cartesiano
ACK_TIMEOUT = 5.0          # s por CMDACK
STATUS_STALE_TIMEOUT = 2.0 # s sem STATUS => ligação considerada morta
SETTLED_STATUS_SAMPLES = 3 # STATUS consecutivos no alvo para confirmar

# HOME documentado do simulador (pose inicial do iRC V15.0.2)
HOME_CART = {"x": 217.4, "y": 0.0, "z": 271.7, "a": 180.0, "b": 0.0, "c": 180.0}

# ---------------------------------------------------------------------------
# Jogo
# ---------------------------------------------------------------------------
X = "X"
O = "O"
EMPTY = " "
DIFFICULTIES = ("Fácil", "Médio", "Impossível")
DEFAULT_DIFFICULTY = "Impossível"
MEDIUM_RANDOM_CHANCE = 0.5

# Motor alternativo: um modelo local do Ollama decide cada jogada da IA.
ALGORITHM_LABEL = "Algoritmo (minimax)"
OLLAMA_URL = (os.environ.get("OLLAMA_URL")
              or "http://127.0.0.1:11434").rstrip("/")
try:
    OLLAMA_TIMEOUT = float(os.environ.get("OLLAMA_TIMEOUT", "60"))
except ValueError:
    OLLAMA_TIMEOUT = 60.0
OLLAMA_MODELS_TIMEOUT = 2.5

# ---------------------------------------------------------------------------
# Visão
# ---------------------------------------------------------------------------
CAMERA_MAX_INDEX = 8
CAMERA_WIDTH = 1280
CAMERA_HEIGHT = 720
CAMERA_FPS = 30
BOARD_WARP_SIZE = 600              # lado da imagem retificada do tabuleiro
CELL_SIZE = BOARD_WARP_SIZE // 3
CELL_CLASSIFY_SIZE = 100           # célula normalizada para classificação
PIECE_TARGET_SIZE = 78             # peça normalizada por bbox (robusto a escala)
MIN_PIECE_COVERAGE = 0.02          # fração mínima de traço para não ser vazia
MAX_PIECE_COVERAGE = 0.65          # acima disto o limiar falhou (fundo escuro)
MIN_CONTRAST = 6.0                 # desvio-padrão mínimo (cinza) para tentar ler
CONFIDENCE_THRESHOLD = 0.60        # abaixo disto a jogada NÃO é aceite sozinha
DETECTION_POLL_MS = 250            # intervalo de processamento na interface

# Calibração automática (4 cantos -> grelha 3x3). Os limites abaixo só geram
# avisos geométricos; a validação de segurança de cada casa é sempre feita.
AUTO_CALIB_MAX_SKEW_MM = 8.0       # desvio à forma de paralelogramo
AUTO_CALIB_MAX_Z_SPREAD_MM = 20.0  # desnível máximo entre cantos
AUTO_CALIB_MAX_ANGLE_SPREAD_DEG = 5.0
AUTO_CALIB_MIN_PITCH_MM = 15.0     # distância mínima entre centros de casas
AUTO_CALIB_MAX_PITCH_MM = 250.0

# ---------------------------------------------------------------------------
# Interface
# ---------------------------------------------------------------------------
APP_TITLE = "ReBeL AI — TIC-TAC-TOE"
WINDOW_MIN_SIZE = (1080, 760)
COLOR_BG = "#10141c"
COLOR_PANEL = "#161c27"
COLOR_ACCENT = "#3ba7ff"
COLOR_X = "#ff5c7a"
COLOR_O = "#4fd48b"
COLOR_TEXT = "#e8edf5"
COLOR_MUTED = "#8a94a6"

# ---------------------------------------------------------------------------
# Testes
# ---------------------------------------------------------------------------
# main.py --test corre o unittest discovery do pacote tests (sem iRC).
