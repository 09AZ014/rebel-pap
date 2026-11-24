r"""
rebel_tictactoe.interface.controls — painel de controlos e estados.
==================================================================
Widgets + callbacks; não executa lógica de jogo nem movimento.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .. import config

_OLLAMA_PREFIX = "Ollama · "


class ControlsPanel(ttk.Frame):
    """Todos os controlos da aplicação, com estados atualizáveis."""

    def __init__(self, master, *,
                 on_new_game, on_restart, on_calibrate,
                 on_robot_toggle, on_motion_toggle, on_stop,
                 on_find_cameras, on_camera_toggle, on_vision_toggle,
                 on_confirm, on_camera_calibrate, on_place_toggle,
                 on_refresh_models, on_engine_change, on_thinking,
                 difficulties=config.DIFFICULTIES,
                 default_difficulty: str = config.DEFAULT_DIFFICULTY,
                 default_symbol: str = "X", **kwargs) -> None:
        super().__init__(master, **kwargs)
        self.symbol_var = tk.StringVar(value=default_symbol)
        self.difficulty_var = tk.StringVar(value=default_difficulty)
        self.camera_var = tk.StringVar(value="")
        self.auto_accept_var = tk.BooleanVar(value=False)
        self.motion_var = tk.BooleanVar(value=False)
        self.place_var = tk.BooleanVar(value=False)
        self.engine_var = tk.StringVar(value=config.ALGORITHM_LABEL)
        self._camera_labels: dict[str, int] = {}
        self._on_engine_change = on_engine_change

        row = 0
        ttk.Label(self, text="Símbolo", style="Section.TLabel").grid(
            row=row, column=0, sticky="w", pady=(4, 2))
        sym_frame = ttk.Frame(self)
        sym_frame.grid(row=row, column=1, sticky="w", pady=(4, 2))
        ttk.Radiobutton(sym_frame, text="X", value="X",
                        variable=self.symbol_var,
                        command=on_new_game).pack(side="left", padx=(0, 8))
        ttk.Radiobutton(sym_frame, text="O", value="O",
                        variable=self.symbol_var,
                        command=on_new_game).pack(side="left")

        row += 1
        ttk.Label(self, text="Dificuldade", style="Section.TLabel").grid(
            row=row, column=0, sticky="w", pady=2)
        self.difficulty_combo = ttk.Combobox(
            self, textvariable=self.difficulty_var, values=list(difficulties),
            state="readonly", width=16)
        self.difficulty_combo.grid(row=row, column=1, sticky="w", pady=2)

        row += 1
        ttk.Label(self, text="Motor da IA", style="Section.TLabel").grid(
            row=row, column=0, sticky="w", pady=2)
        motor_frame = ttk.Frame(self)
        motor_frame.grid(row=row, column=1, sticky="we", pady=2)
        self.engine_combo = ttk.Combobox(
            motor_frame, textvariable=self.engine_var, state="readonly",
            values=[config.ALGORITHM_LABEL], width=17)
        self.engine_combo.pack(side="left", fill="x", expand=True)
        self.engine_combo.bind("<<ComboboxSelected>>", self._engine_changed)
        self.refresh_models_button = ttk.Button(
            motor_frame, text="↻", width=3, command=on_refresh_models)
        self.refresh_models_button.pack(side="left", padx=(6, 0))

        row += 1
        self.engine_status = ttk.Label(
            self, text="Ollama: a procurar…", style="Muted.TLabel")
        self.engine_status.grid(row=row, column=0, columnspan=2, sticky="w",
                                pady=(0, 4))

        row += 1
        ttk.Button(self, text="Ver thinking e prompt da IA",
                   command=on_thinking).grid(
            row=row, column=0, columnspan=2, sticky="we", pady=(0, 4))

        row += 1
        buttons = ttk.Frame(self)
        buttons.grid(row=row, column=0, columnspan=2, sticky="we", pady=(6, 2))
        ttk.Button(buttons, text="NOVO JOGO", style="Accent.TButton",
                   command=on_new_game).pack(side="left", fill="x", expand=True)
        ttk.Button(buttons, text="REINICIAR",
                   command=on_restart).pack(side="left", padx=(6, 0))

        row += 1
        ttk.Separator(self).grid(row=row, column=0, columnspan=2,
                                 sticky="we", pady=8)

        row += 1
        ttk.Label(self, text="Robô (iRC)", style="Section.TLabel").grid(
            row=row, column=0, sticky="w")
        self.robot_status = ttk.Label(self, text="desligado",
                                      style="Muted.TLabel")
        self.robot_status.grid(row=row, column=1, sticky="e")

        row += 1
        self.robot_button = ttk.Button(self, text="Ligar ao ReBeL (simulação)",
                                       command=on_robot_toggle)
        self.robot_button.grid(row=row, column=0, columnspan=2,
                               sticky="we", pady=3)

        row += 1
        self.motion_check = ttk.Checkbutton(
            self, text="Permitir movimentos (ROBOT_ENABLED)",
            variable=self.motion_var, command=self._toggle_motion)
        self.motion_check.grid(row=row, column=0, columnspan=2, sticky="w")
        self._on_motion_toggle = on_motion_toggle

        row += 1
        self.place_check = ttk.Checkbutton(
            self, text="Colocar peças com garra (DOUT)",
            variable=self.place_var, command=self._toggle_place)
        self.place_check.grid(row=row, column=0, columnspan=2, sticky="w")
        self._on_place_toggle = on_place_toggle

        row += 1
        self.stop_button = ttk.Button(self, text="⛔ PARAGEM",
                                      style="Danger.TButton", command=on_stop)
        self.stop_button.grid(row=row, column=0, columnspan=2,
                              sticky="we", pady=(4, 2))

        row += 1
        ttk.Separator(self).grid(row=row, column=0, columnspan=2,
                                 sticky="we", pady=8)

        row += 1
        ttk.Label(self, text="Webcam", style="Section.TLabel").grid(
            row=row, column=0, sticky="w")
        self.webcam_status = ttk.Label(self, text="inativa",
                                       style="Muted.TLabel")
        self.webcam_status.grid(row=row, column=1, sticky="e")

        row += 1
        cam_frame = ttk.Frame(self)
        cam_frame.grid(row=row, column=0, columnspan=2, sticky="we", pady=3)
        self.camera_combo = ttk.Combobox(cam_frame, textvariable=self.camera_var,
                                         state="readonly", width=12)
        self.camera_combo.pack(side="left", fill="x", expand=True)
        ttk.Button(cam_frame, text="Procurar",
                   command=on_find_cameras).pack(side="left", padx=(6, 0))

        row += 1
        cfg_frame = ttk.Frame(self)
        cfg_frame.grid(row=row, column=0, columnspan=2, sticky="we", pady=2)
        self.resolution_var = tk.StringVar(value="1280x720")
        self.resolution_combo = ttk.Combobox(
            cfg_frame, textvariable=self.resolution_var, state="readonly",
            values=["640x480", "1280x720", "1920x1080"], width=10)
        self.resolution_combo.pack(side="left")
        self.fps_var = tk.IntVar(value=config.CAMERA_FPS)
        ttk.Label(cfg_frame, text="FPS").pack(side="left", padx=(8, 2))
        ttk.Spinbox(cfg_frame, from_=5, to=60, textvariable=self.fps_var,
                    width=5).pack(side="left")

        row += 1
        ttk.Button(self, text="Ligar/parar câmara",
                   command=on_camera_toggle).grid(
            row=row, column=0, columnspan=2, sticky="we", pady=2)

        row += 1
        self.vision_check = ttk.Checkbutton(
            self, text="Reconhecimento visual ativo",
            command=self._toggle_vision)
        self.vision_check.grid(row=row, column=0, columnspan=2, sticky="w")
        self._on_vision_toggle = on_vision_toggle

        row += 1
        ttk.Checkbutton(self, text="Aceitar deteções seguras automaticamente",
                        variable=self.auto_accept_var).grid(
            row=row, column=0, columnspan=2, sticky="w")

        row += 1
        self.confirm_button = ttk.Button(
            self, text="Confirmar jogada detetada", state="disabled",
            command=on_confirm)
        self.confirm_button.grid(row=row, column=0, columnspan=2,
                                 sticky="we", pady=2)

        row += 1
        ttk.Button(self, text="Calibrar câmara (4 cantos)",
                   command=on_camera_calibrate).grid(
            row=row, column=0, columnspan=2, sticky="we", pady=2)

        row += 1
        ttk.Button(self, text="Calibrar casas do robô",
                   command=on_calibrate).grid(
            row=row, column=0, columnspan=2, sticky="we", pady=(2, 6))
        self._sync_engine_controls()

    # ------------------------------------------------------------------ #
    def _engine_changed(self, _event=None) -> None:
        self._sync_engine_controls()
        self._on_engine_change()

    def _sync_engine_controls(self) -> None:
        using_llm = self.selected_model() is not None
        self.difficulty_combo.configure(
            state="disabled" if using_llm else "readonly")

    # ------------------------------------------------------------------ #
    def _toggle_motion(self) -> None:
        self._on_motion_toggle(bool(self.motion_var.get()))

    def _toggle_vision(self) -> None:
        self._on_vision_toggle(bool(self.vision_check.instate(["selected"])))

    def _toggle_place(self) -> None:
        self._on_place_toggle(bool(self.place_var.get()))

    # ------------------------------------------------------------------ #
    # Leituras                                                            #
    # ------------------------------------------------------------------ #
    def selected_symbol(self) -> str:
        return self.symbol_var.get()

    def selected_difficulty(self) -> str:
        return self.difficulty_var.get()

    def selected_model(self) -> str | None:
        """Modelo Ollama escolhido, ou None para o algoritmo minimax."""
        value = self.engine_var.get()
        if value.startswith(_OLLAMA_PREFIX):
            return value[len(_OLLAMA_PREFIX):].strip() or None
        return None

    def auto_accept(self) -> bool:
        return bool(self.auto_accept_var.get())

    def selected_camera(self) -> int | None:
        value = self.camera_var.get()
        return self._camera_labels.get(value)

    def selected_resolution(self) -> tuple[int, int]:
        try:
            w, h = self.resolution_var.get().lower().split("x")
            return int(w), int(h)
        except (ValueError, AttributeError):
            return config.CAMERA_WIDTH, config.CAMERA_HEIGHT

    def selected_fps(self) -> int:
        try:
            return max(1, min(60, int(self.fps_var.get())))
        except (tk.TclError, ValueError):
            return config.CAMERA_FPS

    # ------------------------------------------------------------------ #
    # Estados                                                             #
    # ------------------------------------------------------------------ #
    def set_robot_status(self, text: str, ok: bool | None = None) -> None:
        self.robot_status.configure(text=text,
                                    foreground=("#4fd48b" if ok else
                                                "#ff7b7b" if ok is False
                                                else config.COLOR_MUTED))

    def set_webcam_status(self, text: str, ok: bool | None = None) -> None:
        self.webcam_status.configure(text=text,
                                     foreground=("#4fd48b" if ok else
                                                 "#ff7b7b" if ok is False
                                                 else config.COLOR_MUTED))

    def set_engine_status(self, text: str, ok: bool | None = None) -> None:
        self.engine_status.configure(text=text,
                                     foreground=("#4fd48b" if ok else
                                                 "#ff7b7b" if ok is False
                                                 else config.COLOR_MUTED))

    def set_refresh_models_enabled(self, enabled: bool) -> None:
        self.refresh_models_button.configure(
            state="normal" if enabled else "disabled")

    def set_ollama_models(self, models: list[str]) -> None:
        previous = self.engine_var.get()
        current_model = self.selected_model()
        values = [config.ALGORITHM_LABEL] + [
            f"{_OLLAMA_PREFIX}{name}" for name in models]
        self.engine_combo.configure(values=values)
        if current_model is not None and current_model not in models:
            self.engine_var.set(config.ALGORITHM_LABEL)
        elif self.engine_var.get() not in values:
            self.engine_var.set(config.ALGORITHM_LABEL)
        self._sync_engine_controls()
        if self.engine_var.get() != previous:
            self._on_engine_change()

    def set_cameras(self, cameras: list[dict]) -> None:
        self._camera_labels = {
            f"{c['name']} ({c['resolution'][0]}x{c['resolution'][1]})": c["index"]
            for c in cameras}
        values = list(self._camera_labels.keys())
        self.camera_combo.configure(values=values)
        if values and self.camera_var.get() not in values:
            self.camera_var.set(values[0])

    def set_motion_allowed(self, allowed: bool) -> None:
        self.motion_var.set(bool(allowed))

    def set_place_enabled(self, enabled: bool) -> None:
        self.place_var.set(bool(enabled))

    def place_enabled(self) -> bool:
        return bool(self.place_var.get())

    def set_robot_connected(self, connected: bool) -> None:
        self.robot_button.configure(
            text=("Desligar do ReBeL" if connected
                  else "Ligar ao ReBeL (simulação)"))

    def set_confirm_enabled(self, enabled: bool) -> None:
        self.confirm_button.configure(
            state="normal" if enabled else "disabled")


__all__ = ["ControlsPanel"]
