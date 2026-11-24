r"""
rebel_tictactoe.main — ponto de entrada da aplicação.
====================================================
Uso:
    py main.py                       # interface gráfica
    py main.py --test                # testes automáticos (sem iRC)
    py main.py --symbol O --difficulty Fácil
    py main.py --connect             # tenta ligar ao iRC local no arranque

Todos os movimentos são validados pela segurança; SIMULATION=True e
ROBOT_ENABLED=False por defeito.
"""

from __future__ import annotations

import argparse
import sys
import unittest
from pathlib import Path

# Permite `py main.py` a partir da pasta rebel_tictactoe (imports do pacote)
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rebel_tictactoe import config  # noqa: E402


def run_tests() -> int:
    """Corre a suite unittest do projeto, sem ligar ao iRC."""
    package_dir = Path(__file__).resolve().parent
    suite = unittest.defaultTestLoader.discover(
        str(package_dir / "tests"),
        top_level_dir=str(package_dir.parent))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="ReBeL AI — Tic-Tac-Toe (jogo do galo com braço igus)")
    parser.add_argument("--test", action="store_true",
                        help="corre os testes automáticos sem ligar ao iRC")
    parser.add_argument("--symbol", choices=("X", "O"), default="X",
                        help="símbolo do jogador humano (default: X)")
    parser.add_argument("--difficulty", choices=list(config.DIFFICULTIES),
                        default=config.DEFAULT_DIFFICULTY)
    parser.add_argument("--connect", action="store_true",
                        help="tenta ligar ao iRC local ao arrancar")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.test:
        return run_tests()

    try:
        import tkinter as tk
    except ImportError:
        print("[ERRO] Tkinter não está disponível neste Python.")
        return 1

    from rebel_tictactoe.interface.window import TicTacToeApp

    root = tk.Tk()
    app = TicTacToeApp(root, symbol=args.symbol, difficulty=args.difficulty)
    if args.connect:
        app.connect_robot()
    try:
        root.mainloop()
    except KeyboardInterrupt:
        app.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
