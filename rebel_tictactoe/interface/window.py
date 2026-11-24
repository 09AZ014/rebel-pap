r"""
rebel_tictactoe.interface.window — janela principal (Tkinter).
=============================================================
Liga jogo, visão e robô sem permitir atalhos: a IA só escolhe a casa; o
movimento é validado pela segurança e executado em thread separada.

Modo de demonstração sem robô está sempre disponível: o tabuleiro funciona
apenas com o rato.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import cv2
from PIL import Image, ImageTk

from .. import config
from ..game.engine import GameEngine
from ..game.ollama import build_prompts, list_ollama_models
from ..robot.calibration import BoardCalibration, CalibrationError
from ..robot.motion import MotionPlanner
from ..robot.robot_controller import RobotController, RobotError
from ..safety.safety import SafetyController, SafetyError
from ..vision.board_detection import draw_grid, split_cells, warp_board
from ..vision.calibration import CameraCalibration, CameraCalibrationError
from ..vision.camera import CameraError, CameraStream, list_available_cameras
from ..vision.piece_detection import predict_cells
from .board_widget import BoardWidget
from .controls import ControlsPanel
from .robot_calibration import RobotCalibrationDialog
from .thinking_window import OllamaThinkingWindow

log = logging.getLogger(__name__)


class TicTacToeApp:
    """Aplicação completa: jogo + visão + robô."""

    def __init__(self, root: tk.Tk, *, symbol: str = "X",
                 difficulty: str = config.DEFAULT_DIFFICULTY) -> None:
        self.root = root
        self.engine = GameEngine(symbol, difficulty)
        self.safety = SafetyController()
        self.controller = RobotController(safety=self.safety)
        self.calibration = BoardCalibration.load()
        self.camera_calibration = CameraCalibration.load()
        self.motion = MotionPlanner(self.controller, self.calibration,
                                    log_callback=self._motion_log)

        self.camera: CameraStream | None = None
        self._vision_on = False
        self._corner_mode = False
        self._corner_clicks: list[tuple[float, float]] = []
        self._last_frame = None
        self._last_warped = None
        self._last_preds: list[dict] | None = None
        self._preview_scale = (1.0, 1.0)
        self._robot_cell: int | None = None
        self._events: queue.Queue = queue.Queue()
        self._calib_dialog: RobotCalibrationDialog | None = None
        self._thinking_window: OllamaThinkingWindow | None = None
        self._thinking_lines: list[str] = []
        self._thinking_preview = False
        # Um único movimento de cada vez: a casa da IA fica pendente até o
        # braço chegar ao alvo e só então é aplicada ao tabuleiro.
        self._game_token = 0
        self._robot_busy = False
        self._pending_ai_index: int | None = None
        self._pending_ai_token: int | None = None
        self._ai_after_robot = False
        self._ai_thinking = False
        self._ai_request = 0
        self._photo_orig = None
        self._photo_warp = None

        self._build_style()
        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(150, self._poll_events)
        self.root.after(config.DETECTION_POLL_MS, self._vision_tick)
        self.root.bind("<F2>", lambda _event: self.new_game())
        self.root.bind("<F3>", lambda _event: self.restart_game())
        self.root.bind("<F5>", lambda _event: self.open_robot_calibration())
        self.root.bind("<F6>", lambda _event: self.start_corner_calibration())
        self.root.bind("<F8>", lambda _event: self.emergency_stop())
        self.root.after(600, self._robot_tick)
        self._refresh_all()
        self._set_auto_cameras()
        self.root.after(300, self.refresh_ollama_models)

    # ------------------------------------------------------------------ #
    # Construção da UI                                                    #
    # ------------------------------------------------------------------ #
    def _build_style(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=config.COLOR_BG,
                        foreground=config.COLOR_TEXT, font=("Segoe UI", 10))
        style.configure("TFrame", background=config.COLOR_BG)
        style.configure("Panel.TFrame", background=config.COLOR_PANEL)
        style.configure("TLabel", background=config.COLOR_BG,
                        foreground=config.COLOR_TEXT)
        style.configure("Panel.TLabel", background=config.COLOR_PANEL,
                        foreground=config.COLOR_TEXT)
        style.configure("Title.TLabel", font=("Segoe UI", 20, "bold"),
                        foreground=config.COLOR_TEXT)
        style.configure("Mode.TLabel", background="#3a2a10",
                        foreground="#ffd166", font=("Segoe UI", 9, "bold"),
                        padding=(10, 3))
        style.configure("Card.TFrame", background=config.COLOR_PANEL)
        style.configure("Mono.TLabel", background=config.COLOR_PANEL,
                        foreground=config.COLOR_TEXT, font=("Consolas", 9))
        style.configure("Section.TLabel", font=("Segoe UI", 9, "bold"),
                        foreground=config.COLOR_MUTED)
        style.configure("Turn.TLabel", font=("Segoe UI", 14, "bold"),
                        foreground=config.COLOR_ACCENT)
        style.configure("Muted.TLabel", foreground=config.COLOR_MUTED)
        style.configure("TButton", background="#232b3b",
                        foreground=config.COLOR_TEXT, padding=6)
        style.map("TButton", background=[("active", "#2d3850")])
        style.configure("Accent.TButton", background=config.COLOR_ACCENT,
                        foreground="#08101c", font=("Segoe UI", 10, "bold"))
        style.configure("Danger.TButton", background="#7a1f2b",
                        foreground="#ffd7dd", font=("Segoe UI", 10, "bold"))
        style.configure("TCheckbutton", background=config.COLOR_BG,
                        foreground=config.COLOR_TEXT)
        style.map("TCheckbutton", background=[("active", config.COLOR_BG)])
        style.configure("TRadiobutton", background=config.COLOR_BG,
                        foreground=config.COLOR_TEXT)
        style.map("TRadiobutton", background=[("active", config.COLOR_BG)])
        # Campos de texto: o tema clam usa fundo branco por omissão, mas a
        # cor global do texto é clara. Fixa fundo escuro e texto legível.
        field_bg = "#232b3b"
        field_disabled = "#1a202c"
        field_border = "#34405a"
        field_select = "#08101c"
        style.configure(
            "TEntry", fieldbackground=field_bg, foreground=config.COLOR_TEXT,
            insertcolor=config.COLOR_TEXT, background=field_bg,
            bordercolor=field_border, lightcolor=field_border,
            darkcolor=field_bg, selectbackground=config.COLOR_ACCENT,
            selectforeground=field_select, padding=2)
        style.map(
            "TEntry",
            fieldbackground=[("disabled", field_disabled)],
            foreground=[("disabled", config.COLOR_MUTED)])
        style.configure(
            "TSpinbox", fieldbackground=field_bg,
            foreground=config.COLOR_TEXT, insertcolor=config.COLOR_TEXT,
            background=field_bg, arrowcolor=config.COLOR_TEXT,
            bordercolor=field_border, lightcolor=field_border,
            darkcolor=field_bg, selectbackground=config.COLOR_ACCENT,
            selectforeground=field_select, padding=2)
        style.map(
            "TSpinbox",
            fieldbackground=[("disabled", field_disabled)],
            foreground=[("disabled", config.COLOR_MUTED)],
            arrowcolor=[("disabled", config.COLOR_MUTED)])
        style.configure(
            "TCombobox", fieldbackground=field_bg,
            foreground=config.COLOR_TEXT, background=field_bg,
            arrowcolor=config.COLOR_TEXT, bordercolor=field_border,
            lightcolor=field_border, darkcolor=field_bg,
            selectbackground=config.COLOR_ACCENT,
            selectforeground=field_select, padding=2)
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", field_bg),
                             ("disabled", field_disabled)],
            background=[("readonly", field_bg), ("active", "#2d3850"),
                        ("disabled", field_disabled)],
            foreground=[("readonly", config.COLOR_TEXT),
                        ("disabled", config.COLOR_MUTED)],
            arrowcolor=[("disabled", config.COLOR_MUTED)],
            selectbackground=[("readonly", config.COLOR_ACCENT)],
            selectforeground=[("readonly", field_select)])
        self.root.option_add("*TCombobox*Listbox.background", field_bg)
        self.root.option_add("*TCombobox*Listbox.foreground",
                             config.COLOR_TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground",
                             config.COLOR_ACCENT)
        self.root.option_add("*TCombobox*Listbox.selectForeground",
                             field_select)
        # A tabela de pré-visualização da calibração também herda o fundo
        # branco do tema; alinha-a com o resto da interface escura.
        style.configure("Treeview", background=field_bg,
                        fieldbackground=field_bg,
                        foreground=config.COLOR_TEXT,
                        bordercolor=field_border, lightcolor=field_border,
                        darkcolor=field_bg)
        style.map("Treeview",
                  background=[("selected", config.COLOR_ACCENT)],
                  foreground=[("selected", field_select)])
        style.configure("Treeview.Heading", background=field_bg,
                        foreground=config.COLOR_TEXT,
                        bordercolor=field_border, lightcolor=field_border,
                        darkcolor=field_bg)
        style.map("Treeview.Heading",
                  background=[("active", "#2d3850")])
        style.configure("TSeparator", background="#2a3446")

    def _build_ui(self) -> None:
        self.root.title(config.APP_TITLE)
        self.root.minsize(*config.WINDOW_MIN_SIZE)
        self.root.configure(bg=config.COLOR_BG)
        try:
            self.root.geometry("1240x900")
        except tk.TclError:
            pass

        header = ttk.Frame(self.root, padding=(16, 12, 16, 4))
        header.pack(fill="x")
        ttk.Label(header, text=config.APP_TITLE,
                  style="Title.TLabel").pack(side="left")
        self.mode_badge = ttk.Label(header, text="MODO SIMULAÇÃO",
                                    style="Mode.TLabel")
        self.mode_badge.pack(side="left", padx=(12, 0))
        self.turn_label = ttk.Label(header, text="", style="Turn.TLabel")
        self.turn_label.pack(side="right")

        # Barra de estado e diagnóstico ficam reservados antes do tabuleiro,
        # para continuarem visíveis quando a janela é redimensionada.
        self._build_statusbar().pack(side="bottom", fill="x")
        self._build_diagnostics().pack(side="bottom", fill="x")

        main = ttk.Frame(self.root, padding=(16, 8))
        main.pack(fill="both", expand=True)

        # --- tabuleiro -------------------------------------------------- #
        board_frame = ttk.Frame(main)
        board_frame.pack(side="left", fill="y", padx=(0, 14))
        self.board_widget = BoardWidget(board_frame, on_click=self._on_board_click,
                                        size=480)
        self.board_widget.pack()
        self.result_label = ttk.Label(board_frame, text="Novo jogo",
                                      style="Turn.TLabel")
        self.result_label.pack(pady=(10, 0))

        # --- painel direito --------------------------------------------- #
        right = ttk.Frame(main)
        right.pack(side="left", fill="both", expand=True)

        self.controls = ControlsPanel(
            right,
            on_new_game=self.new_game,
            on_restart=self.restart_game,
            on_calibrate=self.open_robot_calibration,
            on_robot_toggle=self.toggle_robot,
            on_motion_toggle=self.toggle_motion,
            on_stop=self.emergency_stop,
            on_find_cameras=self.find_cameras,
            on_camera_toggle=self.toggle_camera,
            on_vision_toggle=self.toggle_vision,
            on_confirm=self.apply_detected_move,
            on_camera_calibrate=self.start_corner_calibration,
            on_place_toggle=self.toggle_placing,
            on_refresh_models=self.refresh_ollama_models,
            on_engine_change=self._on_engine_changed,
            on_thinking=self.open_thinking_window,
        )
        self.controls.pack(fill="x")

        history_frame = ttk.Frame(right)
        history_frame.pack(fill="both", expand=True, pady=(10, 0))
        ttk.Label(history_frame, text="Histórico de jogadas",
                  style="Section.TLabel").pack(anchor="w")
        self.history_text = tk.Text(history_frame, height=5, bg=config.COLOR_PANEL,
                                    fg=config.COLOR_TEXT, relief="flat",
                                    font=("Consolas", 9), state="disabled")
        self.history_text.pack(fill="both", expand=True)

        ttk.Label(history_frame, text="Movimentos do robô",
                  style="Section.TLabel").pack(anchor="w", pady=(6, 0))
        self.motion_text = tk.Text(history_frame, height=4, bg=config.COLOR_PANEL,
                                   fg=config.COLOR_MUTED, relief="flat",
                                   font=("Consolas", 9), state="disabled")
        self.motion_text.pack(fill="both", expand=True)

    def _build_statusbar(self) -> tk.Frame:
        """Faixa inferior com o estado real do simulador (sempre visível)."""
        bar = tk.Frame(self.root, bg="#0b0f16", highlightthickness=1,
                       highlightbackground="#202836")
        self.status_mode = tk.Label(
            bar, text="SIMULAÇÃO", bg="#3a2a10", fg="#ffd166",
            font=("Segoe UI", 9, "bold"), padx=10, pady=3)
        self.status_mode.pack(side="left")

        def chip(text: str) -> tk.Label:
            label = tk.Label(bar, text=text, bg="#0b0f16",
                             fg=config.COLOR_MUTED, font=("Segoe UI", 9),
                             padx=10)
            label.pack(side="left")
            return label

        self.status_robot = chip("iRC desligado")
        self.status_motion = chip("movimentos OFF")
        self.status_calib = chip("casas 0/9")
        self.status_place = chip("garra OFF")
        self.status_vision = chip("visão OFF")
        self.status_hint = tk.Label(
            bar, text="F2 novo · F3 reiniciar · F5 calibrar casas · "
                      "F6 câmara · F8 paragem",
            bg="#0b0f16", fg="#5d6878", font=("Segoe UI", 8), padx=10)
        self.status_hint.pack(side="right")
        return bar

    def _build_diagnostics(self) -> ttk.Frame:
        diag = ttk.Frame(self.root, padding=(16, 4, 16, 8))
        ttk.Label(diag, text="Diagnóstico da visão",
                  style="Section.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(diag, text="Robô (TCP em tempo real)",
                  style="Section.TLabel").grid(row=0, column=3, sticky="w",
                                               padx=(10, 0))

        self.orig_canvas = tk.Canvas(diag, width=260, height=180,
                                     bg="#0b0f16", highlightthickness=1,
                                     highlightbackground="#2a3446")
        self.orig_canvas.grid(row=1, column=0, padx=(0, 8), pady=4)
        self.orig_canvas.bind("<Button-1>", self._on_original_click)
        self.warp_canvas = tk.Canvas(diag, width=180, height=180,
                                     bg="#0b0f16", highlightthickness=1,
                                     highlightbackground="#2a3446")
        self.warp_canvas.grid(row=1, column=1, padx=(0, 8), pady=4)
        self.diag_text = tk.Text(diag, width=34, height=10, bg=config.COLOR_PANEL,
                                 fg=config.COLOR_TEXT, relief="flat",
                                 font=("Consolas", 9), state="disabled")
        self.diag_text.grid(row=1, column=2, sticky="nsew", pady=4)

        card = ttk.Frame(diag, style="Card.TFrame", padding=8)
        card.grid(row=1, column=3, sticky="nsew", padx=(10, 0), pady=4)
        tk.Label(card, text="POSIÇÃO ATUAL DO TCP", bg=config.COLOR_PANEL,
                 fg=config.COLOR_MUTED, font=("Segoe UI", 8, "bold")).pack(
            anchor="w")
        self.tcp_label = tk.Label(card, text="sem ligação ao iRC",
                                  bg=config.COLOR_PANEL, fg=config.COLOR_MUTED,
                                  font=("Consolas", 9), anchor="w")
        self.tcp_label.pack(anchor="w", pady=(2, 0))
        self.ori_label = tk.Label(card, text="—", bg=config.COLOR_PANEL,
                                  fg=config.COLOR_MUTED, font=("Consolas", 9),
                                  anchor="w")
        self.ori_label.pack(anchor="w")
        self.joints_label = tk.Label(card, text="juntas —", bg=config.COLOR_PANEL,
                                     fg=config.COLOR_MUTED,
                                     font=("Consolas", 8), anchor="w",
                                     justify="left")
        self.joints_label.pack(anchor="w", pady=(2, 0))
        ttk.Separator(card).pack(fill="x", pady=6)
        self.calib_label = tk.Label(card, text="casas 0/9 · recolhas 0/2",
                                    bg=config.COLOR_PANEL,
                                    fg=config.COLOR_MUTED,
                                    font=("Segoe UI", 8), anchor="w",
                                    justify="left", wraplength=250)
        self.calib_label.pack(anchor="w")

        diag.columnconfigure(2, weight=1)
        return diag

    def _robot_tick(self) -> None:
        """Atualiza a posição do TCP sem bloquear a interface."""
        state = None
        try:
            state = self.controller.get_state()
        except Exception:                            # leitura instável
            log.debug("estado do robô indisponível", exc_info=True)
        position = (state or {}).get("position")
        if position:
            self.tcp_label.configure(
                text=f"X {position['x']:7.1f}  Y {position['y']:7.1f}  "
                     f"Z {position['z']:7.1f} mm", fg=config.COLOR_TEXT)
            self.ori_label.configure(
                text=f"A {position['a']:6.1f}  B {position['b']:6.1f}  "
                     f"C {position['c']:6.1f} °", fg=config.COLOR_TEXT)
        else:
            self.tcp_label.configure(text="sem ligação ao iRC",
                                     fg=config.COLOR_MUTED)
            self.ori_label.configure(text="—", fg=config.COLOR_MUTED)
        joints = (state or {}).get("joints")
        if joints:
            self.joints_label.configure(
                text=" ".join(f"{axis.upper()} {value:g}"
                              for axis, value in joints.items()))
        else:
            self.joints_label.configure(text="juntas —")
        self._refresh_status()
        self.root.after(600, self._robot_tick)

    def _refresh_status(self) -> None:
        if not hasattr(self, "status_robot"):
            return
        connected = self.controller.connected
        self.status_robot.configure(
            text=(f"iRC {config.HOST}:{config.PORT}" if connected
                  else "iRC desligado"),
            fg="#4fd48b" if connected else config.COLOR_MUTED)
        allowed = self.safety.motion_allowed
        self.status_motion.configure(
            text="movimentos ON" if allowed else "movimentos OFF",
            fg="#4fd48b" if allowed else "#ffd166")
        cells = len(self.calibration.cells)
        if self.calibration.is_calibrated:
            calib_color = "#4fd48b"
        elif cells:
            calib_color = "#ffd166"
        else:
            calib_color = "#ff7b7b"
        self.status_calib.configure(text=f"casas {cells}/9", fg=calib_color)
        placing = self.controls.place_enabled()
        self.status_place.configure(
            text="garra ON" if placing else "garra OFF",
            fg="#4fd48b" if placing else config.COLOR_MUTED)
        self.status_vision.configure(
            text="visão ON" if self._vision_on else "visão OFF",
            fg="#4fd48b" if self._vision_on else config.COLOR_MUTED)
        pickups = len(self.calibration.pickup)
        dout = self.calibration.effective_gripper_dout()
        self.calib_label.configure(
            text=f"casas {cells}/9 · recolhas {pickups}/2 · "
                 f"DOUT {dout if dout is not None else '—'}\n"
                 f"velocidade {self.calibration.velocity:g} mm/s · "
                 f"aproximação {self.calibration.approach_height:g} mm")

    # ------------------------------------------------------------------ #
    # Estado da interface                                                 #
    # ------------------------------------------------------------------ #
    def _refresh_all(self) -> None:
        state = self.engine.state
        self.board_widget.render(cells=state.board.cells,
                                 winning_line=self.engine.winning_line(),
                                 robot_cell=self._robot_cell,
                                 thinking=self.engine.needs_ai_move)
        self.turn_label.configure(
            text=self.engine.status_text(),
            foreground=(
                config.COLOR_MUTED if state.is_over else
                config.COLOR_ACCENT if self.engine.needs_ai_move else
                config.COLOR_X if self.engine.human_symbol == config.X
                else config.COLOR_O))
        self.result_label.configure(
            text=state.result_text() if state.is_over else "Novo jogo")
        self._set_text(self.history_text,
                       "\n".join(state.history_text()) or "— sem jogadas —")
        self._update_confirm_state()
        self._refresh_status()

    @staticmethod
    def _set_text(widget: tk.Text, text: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def _motion_log(self, message: str) -> None:
        self._events.put(("motion_log", message))

    # ------------------------------------------------------------------ #
    # Jogo                                                                #
    # ------------------------------------------------------------------ #
    def new_game(self) -> None:
        self._game_token += 1
        self._pending_ai_index = None
        self._pending_ai_token = None
        self._ai_after_robot = False
        self._ai_request += 1
        self._ai_thinking = False
        self.engine.new_game(self.controls.selected_symbol(),
                             self.controls.selected_difficulty())
        self._robot_cell = None
        self.safety.clear_emergency()
        self._refresh_all()
        if self.engine.needs_ai_move:
            self.root.after(400, self._ai_turn)

    def restart_game(self) -> None:
        self._game_token += 1
        self._pending_ai_index = None
        self._pending_ai_token = None
        self._ai_after_robot = False
        self._ai_request += 1
        self._ai_thinking = False
        self.engine.state.reset()
        self._robot_cell = None
        self.safety.clear_emergency()
        self._refresh_all()
        if self.engine.needs_ai_move:
            self.root.after(400, self._ai_turn)

    def _on_board_click(self, index: int) -> None:
        self._human_move(index, source="humano")

    def _human_move(self, index: int, source: str = "humano") -> None:
        result = self.engine.human_move(index, source=source)
        if not result.ok:
            self.turn_label.configure(text=result.message)
            return
        self._refresh_all()
        if not self.engine.is_over and self.engine.needs_ai_move:
            self.root.after(450, self._ai_turn)

    def _ai_turn(self) -> None:
        if self.engine.is_over or not self.engine.needs_ai_move:
            return
        if self._robot_busy:
            # Uma jogada anterior ainda está no braço: retoma quando terminar.
            self._ai_after_robot = True
            return
        if self._ai_thinking:
            return

        model = self.controls.selected_model()
        if model is not None:
            self._ai_request += 1
            request = self._ai_request
            token = self._game_token
            self._ai_thinking = True
            self.controls.set_engine_status(f"Ollama: {model} a pensar…")
            self.board_widget.render(
                cells=self.engine.board.cells,
                winning_line=self.engine.winning_line(),
                robot_cell=self._robot_cell, thinking=True)
            self.turn_label.configure(
                text=f"Ollama · {model} está a pensar…",
                foreground=config.COLOR_ACCENT)
            self.root.update_idletasks()
            threading.Thread(
                target=self._run_ollama_choice,
                args=(request, token, model), daemon=True).start()
            return

        try:
            index = self.engine.choose_ai_move()
        except ValueError as exc:
            self.turn_label.configure(text=str(exc))
            return
        self._begin_ai_move(index)

    def _run_ollama_choice(self, request: int, token: int,
                           model: str) -> None:
        try:
            index = self.engine.choose_ai_move(
                model=model, trace=self._ollama_trace)
        except Exception as exc:                     # rede, modelo ou JSON
            log.warning("Ollama não conseguiu escolher jogada: %s", exc)
            self._events.put(
                ("ai_choice", request, token, model, None, str(exc)))
        else:
            self._events.put(
                ("ai_choice", request, token, model, index, None))

    def _on_engine_changed(self) -> None:
        """Troca de motor: invalida um pedido antigo e retoma a vez da IA."""
        self._ai_request += 1
        self._ai_thinking = False
        if self.engine.needs_ai_move and not self._robot_busy:
            self.root.after(120, self._ai_turn)

    def _ollama_trace(self, message: str) -> None:
        """Guarda o histórico e publica a atualização no loop do Tk.

        A lista é atualizada aqui, na thread do pedido, para que o texto
        continue disponível mesmo que um evento de interface seja perdido.
        """
        stamp = time.strftime("%H:%M:%S")
        entry = f"[{stamp}] {message}"
        self._thinking_lines.append(entry)
        del self._thinking_lines[:-120]
        self._events.put(("ai_thinking", entry))

    def _thinking_placeholder(self) -> str:
        """Conteúdo útil quando ainda não houve qualquer pedido ao Ollama."""
        model = self.controls.selected_model()
        if model is not None:
            status = (
                f"Modelo selecionado: {model}.\n"
                "Ainda não houve pedidos nesta sessão: o primeiro pedido "
                "aparece aqui assim que for a vez da IA.")
        else:
            status = (
                "Nenhum modelo Ollama está selecionado.\n"
                "Em “Motor da IA”, escolhe “Ollama · nome-do-modelo”. "
                "Com “Algoritmo (minimax)” não há thinking do Ollama.")
        system_prompt, game_prompt = build_prompts(
            self.engine.board, self.engine.ai_symbol)
        return "\n\n".join([
            "Histórico de thinking",
            status,
            f"Prompt do sistema (funções e regras):\n{system_prompt}",
            f"Prompt da jogada (pré-visualização):\n{game_prompt}",
        ])

    def open_thinking_window(self) -> None:
        window = self._thinking_window
        if window is None or not window.winfo_exists():
            window = OllamaThinkingWindow(self.root)
            self._thinking_window = window
        if self._thinking_lines:
            window.set_text("\n\n".join(self._thinking_lines))
            self._thinking_preview = False
        else:
            window.set_text(self._thinking_placeholder())
            self._thinking_preview = True
        window.show()

    def refresh_ollama_models(self) -> None:
        self.controls.set_refresh_models_enabled(False)
        self.controls.set_engine_status("Ollama: a procurar…")
        threading.Thread(target=self._load_ollama_models,
                         daemon=True).start()

    def _load_ollama_models(self) -> None:
        try:
            models = list_ollama_models()
        except Exception as exc:
            log.warning("Ollama indisponível: %s", exc)
            self._events.put(("ollama_models", [], str(exc)))
        else:
            self._events.put(("ollama_models", models, None))

    def _begin_ai_move(self, index: int) -> None:
        if self.engine.is_over or not self.engine.needs_ai_move:
            self._refresh_all()
            return
        if self._robot_busy:
            self._ai_after_robot = True
            return
        if (not isinstance(index, int) or isinstance(index, bool)
                or not self.engine.board.is_valid(index)):
            self._report_ai_error(
                f"A IA devolveu uma jogada inválida: {index!r}.")
            return

        row, col = divmod(index, 3)
        token = self._game_token
        self._pending_ai_index = index
        self._pending_ai_token = token
        self._robot_cell = index
        self.board_widget.render(
            cells=self.engine.board.cells,
            winning_line=self.engine.winning_line(),
            robot_cell=index, thinking=True)
        self.turn_label.configure(
            text=f"IA escolheu a casa {index + 1} — braço a apontar…")
        self.root.update_idletasks()

        if self.controller.connected and self.safety.motion_allowed:
            placing = (self.controls.place_enabled()
                       and self.calibration.effective_gripper_dout() is not None)
            self._robot_busy = True
            if placing:
                self.controls.set_robot_status(
                    f"a colocar peça na casa {index + 1}…", None)
                threading.Thread(
                    target=self._run_robot_place,
                    args=(token, index, row, col, self.engine.ai_symbol),
                    daemon=True).start()
            else:
                self.controls.set_robot_status(
                    f"a apontar casa {index + 1}…", None)
                threading.Thread(
                    target=self._run_robot_point,
                    args=(token, index, row, col),
                    daemon=True).start()
        else:
            self.controls.set_robot_status(
                "modo virtual (sem movimento)", None)
            self._commit_ai(index)

    def _report_ai_error(self, message: str) -> None:
        self._ai_thinking = False
        self.controls.set_engine_status("Ollama: jogada falhou", False)
        self.turn_label.configure(
            text="Ollama não conseguiu jogar.", foreground="#ff7b7b")
        messagebox.showerror(
            "Ollama",
            f"{message}\n\nPodes escolher outro modelo, voltar a "
            "'Algoritmo (minimax)' ou reiniciar a partida.")


    def _commit_ai(self, index: int) -> None:
        """Confirma no tabuleiro a casa que o braço acabou de apontar."""
        if self._pending_ai_index != index:
            return
        self._pending_ai_index = None
        self._pending_ai_token = None
        result = self.engine.play_ai_move(index)
        if not result.ok or result.record is None:
            self.turn_label.configure(text=result.message)
            return
        self._robot_cell = result.record.index
        self._refresh_all()

    # ------------------------------------------------------------------ #
    # Robô                                                                #
    # ------------------------------------------------------------------ #
    def toggle_robot(self) -> None:
        if self.controller.connected:
            self.controls.set_robot_status("a desligar…", None)
            threading.Thread(target=self._disconnect_robot, daemon=True).start()
        else:
            self.controls.set_robot_status("a ligar…", None)
            threading.Thread(target=self._connect_robot, daemon=True).start()

    def connect_robot(self) -> None:
        """Chamado por main.py --connect (assíncrono)."""
        self.toggle_robot()

    def _connect_robot(self) -> None:
        try:
            self.controller.connect()
            self._events.put(("robot", True,
                              f"ligado a {config.HOST}:{config.PORT}"))
        except (RobotError, SafetyError) as exc:
            self._events.put(("robot", False, str(exc)))

    def _disconnect_robot(self) -> None:
        try:
            self.controller.close()
        finally:
            self._events.put(("robot", False, "desligado"))

    def toggle_motion(self, allowed: bool) -> None:
        try:
            self.safety.allow_motion(allowed)
            if allowed and not self.calibration.is_calibrated:
                self.controls.set_motion_allowed(False)
                messagebox.showwarning(
                    "Calibração em falta",
                    "Configura as nove casas do robô antes de permitir "
                    "movimentos.\n\nBotão: 'Calibrar casas do robô'.")
                return
            self.controls.set_robot_status(
                "movimentos permitidos" if allowed else "movimentos bloqueados",
                True if allowed else None)
        except SafetyError as exc:
            self.controls.set_motion_allowed(False)
            messagebox.showerror("Segurança", str(exc))

    def emergency_stop(self) -> None:
        self.motion.stop()
        self.controls.set_motion_allowed(False)
        self.controls.set_place_enabled(False)
        self.controls.set_robot_status("PARAGEM DE EMERGÊNCIA ATIVA", False)
        self.root.after(0, lambda: messagebox.showwarning(
            "Paragem de emergência",
            "Movimento parado. Usa NOVO JOGO/REINICIAR para limpar a paragem."))

    def _run_robot_point(self, token: int, index: int, row: int,
                         col: int) -> None:
        result = self.motion.point_to_cell(row, col)
        self._events.put(("ai_motion_done", token, index, result))

    def _run_robot_place(self, token: int, index: int, row: int, col: int,
                         symbol: str) -> None:
        result = self.motion.place_piece(row, col, symbol)
        self._events.put(("ai_motion_done", token, index, result))

    def toggle_placing(self, enabled: bool) -> None:
        """Ativa a colocação só com tudo calibrado (nunca inventa posições)."""
        if not enabled:
            self.controls.set_robot_status("colocação desligada", None)
            return
        if not self.calibration.is_calibrated:
            self.controls.set_place_enabled(False)
            messagebox.showwarning(
                "Calibração em falta",
                "Configura as nove casas antes de colocar peças.")
            return
        if self.calibration.effective_gripper_dout() is None:
            self.controls.set_place_enabled(False)
            messagebox.showwarning(
                "Garra", "Indica o DOUT da garra no diálogo de calibração "
                "(ou em REBEL_TTT_GRIPPER_DOUT) antes de colocar peças.")
            return
        missing: list[str] = []
        for symbol in (self.engine.ai_symbol, self.engine.human_symbol):
            try:
                self.calibration.get_pickup_point(symbol)
            except CalibrationError:
                missing.append(symbol)
        if missing:
            self.controls.set_place_enabled(False)
            messagebox.showwarning(
                "Pontos de recolha",
                "Falta calibrar o ponto de recolha das peças "
                f"{', '.join(sorted(set(missing)))}.\n\nBotão: "
                "'Calibrar casas do robô'.")
            return
        if not self.safety.motion_allowed:
            messagebox.showinfo(
                "Movimentos",
                "A colocação está pronta, mas os movimentos continuam "
                "bloqueados. Ativa 'Permitir movimentos'.")
        self.controls.set_robot_status("colocação com garra pronta", True)

    # ------------------------------------------------------------------ #
    # Webcam / visão                                                      #
    # ------------------------------------------------------------------ #
    def _set_auto_cameras(self) -> None:
        try:
            cameras = list_available_cameras()
        except Exception as exc:                     # driver instável
            log.warning("listagem de câmaras falhou: %s", exc)
            cameras = []
        self.controls.set_cameras(cameras)
        if cameras:
            self.controls.set_webcam_status("pronta", None)
        else:
            self.controls.set_webcam_status("nenhuma câmara", False)

    def find_cameras(self) -> None:
        self._set_auto_cameras()

    def toggle_camera(self) -> None:
        if self.camera is not None and self.camera.running:
            self.camera.stop()
            self.camera = None
            self.controls.set_webcam_status("inativa", None)
            return
        index = self.controls.selected_camera()
        if index is None:
            index = 0
        try:
            width, height = self.controls.selected_resolution()
            self.camera = CameraStream(index, width, height,
                                       self.controls.selected_fps())
            self.camera.start()
            self.controls.set_webcam_status(f"câmara {index} ativa", True)
        except CameraError as exc:
            self.camera = None
            self.controls.set_webcam_status("falha na câmara", False)
            messagebox.showerror("Webcam", str(exc))

    def toggle_vision(self, enabled: bool) -> None:
        if enabled and not self.camera_calibration.is_calibrated:
            self.controls.vision_check.state(["!selected"])
            messagebox.showwarning(
                "Calibração da câmara",
                "Antes de ativar a visão, calibra os 4 cantos do tabuleiro "
                "com o botão 'Calibrar câmara (4 cantos)'.")
            return
        if enabled and (self.camera is None or not self.camera.running):
            self.controls.vision_check.state(["!selected"])
            messagebox.showwarning("Webcam", "Liga primeiro a câmara.")
            return
        self._vision_on = enabled
        self.controls.set_webcam_status(
            "reconhecimento ativo" if enabled else "câmara ativa", True)

    def start_corner_calibration(self) -> None:
        if self.camera is None or not self.camera.running:
            messagebox.showwarning("Webcam", "Liga a câmara primeiro.")
            return
        self._corner_mode = True
        self._corner_clicks = []
        messagebox.showinfo(
            "Calibrar câmara",
            "Clica os 4 cantos EXTERIORES do tabuleiro na imagem "
            "de diagnóstico, por esta ordem:\n\n"
            "1) topo-esquerdo  2) topo-direito\n"
            "3) baixo-direito  4) baixo-esquerdo")

    def _on_original_click(self, event) -> None:
        if not self._corner_mode:
            return
        sx, sy = self._preview_scale
        self._corner_clicks.append((event.x * sx, event.y * sy))
        self._draw_corner_markers()
        if len(self._corner_clicks) == 4:
            try:
                self.camera_calibration.set_corners(self._corner_clicks)
                self.camera_calibration.save()
                self.controls.set_webcam_status("câmara calibrada", True)
            except CameraCalibrationError as exc:
                messagebox.showerror("Calibração", str(exc))
            self._corner_mode = False
            self._corner_clicks = []

    def _draw_corner_markers(self) -> None:
        sx, sy = self._preview_scale
        for i, (x, y) in enumerate(self._corner_clicks, 1):
            px, py = x / sx, y / sy
            self.orig_canvas.create_oval(px - 5, py - 5, px + 5, py + 5,
                                         outline="#ffd166", width=2)
            self.orig_canvas.create_text(px + 9, py - 9, text=str(i),
                                         fill="#ffd166", font=("Segoe UI", 9, "bold"))

    def _vision_tick(self) -> None:
        try:
            self._vision_step()
        except Exception:                            # nunca matar o loop Tk
            log.exception("erro no ciclo de visão")
        finally:
            self.root.after(config.DETECTION_POLL_MS, self._vision_tick)

    def _vision_step(self) -> None:
        if self.camera is None or not self.camera.running:
            return
        frame = self.camera.read()
        if frame is None:
            if self.camera.error:
                self.controls.set_webcam_status("falha na leitura", False)
            return
        self._last_frame = frame
        self._show_image(self.orig_canvas, frame, 260, 180, "orig")
        if self._corner_mode:
            self._draw_corner_markers()

        if not (self._vision_on and self.camera_calibration.is_calibrated):
            return
        warped = warp_board(frame, self.camera_calibration.get_corners())
        self._last_warped = warped
        cells = split_cells(warped)
        preds = predict_cells(cells)
        self._last_preds = preds
        annotated = draw_grid(warped,
                              [p["symbol"] for p in preds],
                              [p["confidence"] for p in preds])
        self._show_image(self.warp_canvas, annotated, 180, 180, "warp")
        self._update_diagnostics(preds)
        self._update_confirm_state()
        if self.controls.auto_accept():
            self.apply_detected_move(silent=True)

    def _show_image(self, canvas: tk.Canvas, frame_bgr, max_w: int, max_h: int,
                    slot: str) -> None:
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        image = Image.fromarray(rgb)
        image.thumbnail((max_w, max_h))
        photo = ImageTk.PhotoImage(image)
        if slot == "orig":
            self._photo_orig = photo
            self._preview_scale = (frame_bgr.shape[1] / max(1, image.width),
                                   frame_bgr.shape[0] / max(1, image.height))
        else:
            self._photo_warp = photo
        canvas.delete("all")
        canvas.create_image(0, 0, anchor="nw", image=photo)

    def _update_diagnostics(self, preds: list[dict]) -> None:
        lines = ["casa  símbolo  confiança  estado"]
        for p in preds:
            name = p["symbol"] or "vazio"
            status = "ok" if p["valid"] else "INCERTA"
            lines.append(f" {p['index']}      {name:<5}   {p['confidence']:.2f}"
                         f"     {status}")
        lines.append("")
        lines.append("Clique num canto do tabuleiro só no modo de calibração.")
        self._set_text(self.diag_text, "\n".join(lines))

    # ------------------------------------------------------------------ #
    # Aplicar jogada detetada                                             #
    # ------------------------------------------------------------------ #
    def _detected_board_symbols(self) -> list[str] | None:
        if self._last_preds is None:
            return None
        return [p["symbol"] or config.EMPTY for p in self._last_preds]

    def _detected_human_move(self) -> tuple[int, float] | None:
        """Casa nova legítima do humano, se a leitura for coerente/segura."""
        if self._last_preds is None or self.engine.is_over:
            return None
        if self.engine.state.current_player != self.engine.human_symbol:
            return None
        detected = self._detected_board_symbols()
        if detected is None:
            return None
        current = self.engine.board.cells
        for i in range(9):
            if current[i] != config.EMPTY and detected[i] != current[i]:
                return None            # leitura contradiz o tabuleiro
        new_cells = [i for i in range(9)
                     if current[i] == config.EMPTY
                     and detected[i] == self.engine.human_symbol]
        if len(new_cells) != 1:
            return None
        index = new_cells[0]
        pred = self._last_preds[index]
        if not pred["valid"]:
            return None
        return index, pred["confidence"]

    def _update_confirm_state(self) -> None:
        move = self._detected_human_move()
        if move is None:
            self.controls.set_confirm_enabled(False)
            return
        index, conf = move
        row, col = divmod(index, 3)
        self.controls.confirm_button.configure(
            text=f"Confirmar jogada detetada: linha {row + 1}, "
                 f"coluna {col + 1} ({conf:.0%})")
        self.controls.set_confirm_enabled(True)

    def apply_detected_move(self, silent: bool = False) -> None:
        move = self._detected_human_move()
        if move is None:
            if not silent:
                messagebox.showinfo(
                    "Visão", "Não há nenhuma jogada nova, coerente e segura "
                    "para aplicar.\n\nPodes jogar com o rato.")
            return
        index, _conf = move
        self._human_move(index, source="webcam")

    # ------------------------------------------------------------------ #
    # Calibração das casas do robô                                        #
    # ------------------------------------------------------------------ #
    def open_robot_calibration(self) -> None:
        """Diálogo com calibração automática (4 cantos) e manual."""
        dialog = self._calib_dialog
        if dialog is not None and dialog.winfo_exists():
            dialog.deiconify()
            dialog.lift()
            dialog.focus_set()
            return
        self._calib_dialog = RobotCalibrationDialog(
            self.root,
            calibration=self.calibration,
            controller=self.controller,
            safety=self.safety,
            on_saved=self._on_calibration_saved)

    def _on_calibration_saved(self, calibration: BoardCalibration) -> None:
        self.calibration = calibration
        self.motion.calibration = calibration
        self.controls.set_robot_status(
            f"calibração guardada · casas {len(calibration.cells)}/9", True)
        self._refresh_status()

    # ------------------------------------------------------------------ #
    # Eventos de threads                                                  #
    # ------------------------------------------------------------------ #
    def _poll_events(self) -> None:
        try:
            while True:
                event = self._events.get_nowait()
                self._handle_event(event)
        except queue.Empty:
            pass
        finally:
            self._refresh_status()
            self.root.after(150, self._poll_events)

    def _handle_event(self, event: tuple) -> None:
        kind = event[0]
        if kind == "motion_log":
            current = self.motion_text.get("1.0", "end").strip()
            lines = [ln for ln in current.splitlines() if ln and ln != "—"]
            lines.append(f"• {event[1]}")
            self._set_text(self.motion_text, "\n".join(lines[-8:]))
        elif kind == "ollama_models":
            models, error = event[1], event[2]
            self.controls.set_refresh_models_enabled(True)
            if error:
                self.controls.set_engine_status("Ollama indisponível", False)
                return
            self.controls.set_ollama_models(models)
            if models:
                self.controls.set_engine_status(
                    f"Ollama: {len(models)} modelo(s)", True)
            else:
                self.controls.set_engine_status("Ollama: sem modelos", False)
        elif kind == "ai_thinking":
            message = event[1]
            window = self._thinking_window
            if window is not None and window.winfo_exists():
                if self._thinking_preview:
                    window.set_text("\n\n".join(self._thinking_lines))
                    self._thinking_preview = False
                else:
                    window.append(message)
        elif kind == "ai_choice":
            _kind, request, token, model, index, error = event
            if request != self._ai_request or token != self._game_token:
                return
            self._ai_thinking = False
            if not self.engine.needs_ai_move:
                self._refresh_all()
                return
            if error:
                self._report_ai_error(
                    f"O modelo {model} não conseguiu escolher uma jogada.\n"
                    f"{error}")
                return
            self.controls.set_engine_status(f"Ollama: {model}", True)
            self._begin_ai_move(index)
        elif kind == "robot":
            ok, message = event[1], event[2]
            if ok:
                state = self.controller.get_state()
                pos = state.get("position") or {}
                self.controls.set_robot_status(
                    f"ligado ({pos.get('x', '?')}, {pos.get('y', '?')}, "
                    f"{pos.get('z', '?')})", True)
                self.controls.set_robot_connected(True)
            else:
                self.controls.set_robot_status(message, False)
                self.controls.set_robot_connected(False)
                self.controls.set_motion_allowed(False)
                if message != "desligado":
                    messagebox.showerror("ReBeL", message)
        elif kind == "ai_motion_done":
            _kind, token, index, result = event
            self._robot_busy = False
            stale = (token != self._game_token
                     or self._pending_ai_token != token
                     or self._pending_ai_index != index)
            if result.ok:
                self.controls.set_robot_status("alvo atingido", True)
            else:
                self.controls.set_robot_status("movimento falhou", False)
                self._events.put(("motion_log", f"falhou: {result.message}"))
            if stale:
                # A partida foi reiniciada enquanto o braço se movia: a
                # jogada antiga não pode entrar no tabuleiro novo.
                self._pending_ai_index = None
                self._pending_ai_token = None
                if self.engine.needs_ai_move:
                    self._ai_after_robot = True
            else:
                self._commit_ai(index)
            if self._ai_after_robot and not self._robot_busy:
                self._ai_after_robot = False
                self.root.after(150, self._ai_turn)

    # ------------------------------------------------------------------ #
    # Fecho                                                               #
    # ------------------------------------------------------------------ #
    def close(self) -> None:
        try:
            if self.camera is not None:
                self.camera.stop()
        except Exception:
            pass
        try:
            if self.controller.connected:
                self.controller.close()
        except Exception:
            pass
        self.root.destroy()


__all__ = ["TicTacToeApp"]
