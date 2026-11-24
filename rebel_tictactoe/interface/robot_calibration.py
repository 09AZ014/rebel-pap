"""
rebel_tictactoe.interface.robot_calibration — diálogo de calibração.
====================================================================
Três abas:

* **Automático (4 cantos)** — ensina os cantos exteriores com a posição atual
  do TCP (leitura passiva) ou valores à mão; gera as 9 casas por interpolação
  bilinear e mostra avisos geométricos + validação de segurança.
* **Manual (9 casas)** — edição directa de cada casa e dos parâmetros.
* **Recolhas e garra** — pilhas X/O, DOUT, alturas de aproximação/largar.

Nenhum botão move o robô: a captura só lê `get_state()` e guardar só escreve o
JSON. A validação usa o SafetyController e recusa alvos inválidos.
"""

from __future__ import annotations

import math
import tkinter as tk
from tkinter import ttk

from .. import config
from ..robot.auto_calibration import (CORNER_KEYS, CORNER_LABELS, CornerSet,
                                      GridReport, analyse,
                                      capture_current_position,
                                      suggest_corners)
from ..robot.calibration import AXES, BoardCalibration, CalibrationError
from ..safety.safety import SafetyError
from ..robot.robot_controller import RobotController


def _fmt(value: object) -> str:
    if value is None or value == "":
        return ""
    try:
        return f"{float(value):.1f}"
    except (TypeError, ValueError):
        return str(value)


def _number(text: object, name: str) -> float:
    raw = str(text).strip().replace(",", ".")
    if not raw:
        raise CalibrationError(f"{name}: valor vazio")
    try:
        value = float(raw)
    except ValueError as exc:
        raise CalibrationError(f"{name}: {raw!r} não é numérico") from exc
    if not math.isfinite(value):
        raise CalibrationError(f"{name}: valor não finito")
    return value


class RobotCalibrationDialog(tk.Toplevel):
    """Janela de calibração automática e manual (nunca move o robô)."""

    def __init__(self, master, *, calibration: BoardCalibration,
                 controller: RobotController, safety,
                 on_saved=None) -> None:
        super().__init__(master)
        self.calibration = calibration
        self.controller = controller
        self.safety = safety
        self._on_saved = on_saved
        self._cell_vars: dict[int, dict[str, tk.StringVar]] = {}
        self._corner_vars: dict[str, dict[str, tk.StringVar]] = {}
        self._pickup_vars: dict[str, dict[str, tk.StringVar]] = {}
        self._auto_corners: CornerSet | None = None
        self._auto_report: GridReport | None = None
        self._corners_derived = False

        self.title("Calibração — nove casas do robô")
        self.configure(bg=config.COLOR_BG)
        self.transient(master)
        width = min(1060, max(900, self.winfo_screenwidth() - 100))
        height = min(720, max(560, self.winfo_screenheight() - 100))
        x = max(10, (self.winfo_screenwidth() - width) // 2)
        y = max(10, (self.winfo_screenheight() - height) // 2 - 20)
        try:
            self.geometry(f"{width}x{height}+{x}+{y}")
        except tk.TclError:
            pass
        self.minsize(900, 560)
        self.bind("<Escape>", lambda _event: self.destroy())
        self._build()

    # ------------------------------------------------------------------ #
    # Construção                                                          #
    # ------------------------------------------------------------------ #
    def _build(self) -> None:
        container = ttk.Frame(self, padding=10)
        container.pack(fill="both", expand=True)
        self.notebook = ttk.Notebook(container)
        self.notebook.pack(fill="both", expand=True)
        self.auto_tab = self._build_auto_tab(self.notebook)
        self.manual_tab = self._build_manual_tab(self.notebook)
        self.gripper_tab = self._build_gripper_tab(self.notebook)
        self.notebook.add(self.auto_tab, text="Automático (4 cantos)")
        self.notebook.add(self.manual_tab, text="Manual (9 casas)")
        self.notebook.add(self.gripper_tab, text="Recolhas e garra")

        footer = ttk.Frame(container)
        footer.pack(fill="x", pady=(10, 0))
        self.status = tk.Text(footer, height=4, bg=config.COLOR_PANEL,
                              fg=config.COLOR_TEXT, relief="flat",
                              font=("Consolas", 9), state="disabled",
                              wrap="word")
        self.status.pack(side="left", fill="both", expand=True)
        buttons = ttk.Frame(footer)
        buttons.pack(side="left", fill="y", padx=(10, 0))
        ttk.Button(buttons, text="Validar tudo",
                   command=self._validate_clicked).pack(fill="x")
        ttk.Button(buttons, text="Guardar tudo", style="Accent.TButton",
                   command=self._save).pack(fill="x", pady=6)
        ttk.Button(buttons, text="Fechar",
                   command=self.destroy).pack(fill="x")
        self._set_status(
            "Nada é movido por este diálogo.\n"
            "1) Ensina os 4 cantos exteriores → 2) Gera as 9 casas → "
            "3) Valida → 4) Guarda.")

    # -- aba automática -------------------------------------------------- #
    def _build_auto_tab(self, notebook: ttk.Notebook) -> ttk.Frame:
        tab = ttk.Frame(notebook, padding=10)
        ttk.Label(
            tab,
            text=("Ensina os quatro cantos EXTERIORES do tabuleiro. Move o TCP "
                  "no iRC até cada canto e clica 'Posição atual' (só lê; não "
                  "move). As nove casas são interpoladas e validadas."),
            style="Muted.TLabel", wraplength=920, justify="left").grid(
            row=0, column=0, columnspan=9, sticky="w", pady=(0, 8))

        # Se os cantos nunca foram guardados mas já existem 9 casas, deriva-os
        # da grelha atual para que a geração funcione sem repetir as medições.
        prefill = {key: dict(pos)
                   for key, pos in self.calibration.corners.items()}
        if not prefill:
            derived = suggest_corners(self.calibration.cells)
            if derived is not None:
                prefill = derived.as_dict()
                self._corners_derived = True

        ttk.Label(tab, text="Canto", style="Section.TLabel").grid(
            row=1, column=0, sticky="w", padx=(0, 6))
        for column, axis in enumerate(AXES, start=1):
            ttk.Label(tab, text=axis).grid(row=1, column=column, padx=3)

        for offset, key in enumerate(CORNER_KEYS, start=2):
            ttk.Label(tab, text=CORNER_LABELS[key]).grid(
                row=offset, column=0, sticky="w", padx=(0, 6), pady=2)
            variables: dict[str, tk.StringVar] = {}
            existing = prefill.get(key, {})
            for column, axis in enumerate(AXES, start=1):
                var = tk.StringVar(value=_fmt(existing.get(axis)))
                ttk.Entry(tab, textvariable=var, width=9).grid(
                    row=offset, column=column, padx=3, pady=2)
                variables[axis] = var
            self._corner_vars[key] = variables
            ttk.Button(tab, text="Posição atual",
                       command=lambda k=key: self._capture_corner(k)).grid(
                row=offset, column=7, padx=(10, 0))

        actions = ttk.Frame(tab)
        actions.grid(row=6, column=0, columnspan=9, sticky="we", pady=(10, 4))
        ttk.Button(actions, text="Gerar 9 casas",
                   command=self._generate).pack(side="left")
        ttk.Button(actions, text="Limpar cantos",
                   command=self._clear_corners).pack(side="left", padx=(6, 0))
        self.generate_label = ttk.Label(actions, text="",
                                        style="Muted.TLabel",
                                        wraplength=430)
        self.generate_label.pack(side="left", padx=(12, 0))
        self._update_corner_hint()

        columns = ("casa",) + AXES
        self.preview = ttk.Treeview(tab, columns=columns, show="headings",
                                    height=9)
        for name in columns:
            self.preview.heading(name, text=name)
            self.preview.column(name, width=52 if name != "casa" else 62,
                                anchor="center")
        self.preview.grid(row=7, column=0, columnspan=4, sticky="nsew",
                          pady=(6, 0))

        self.auto_report_text = tk.Text(tab, width=46, height=9,
                                        bg=config.COLOR_PANEL,
                                        fg=config.COLOR_TEXT, relief="flat",
                                        font=("Consolas", 9), state="disabled",
                                        wrap="word")
        self.auto_report_text.grid(row=7, column=4, columnspan=5,
                                   sticky="nsew", padx=(10, 0), pady=(6, 0))
        tab.columnconfigure(4, weight=1)
        tab.rowconfigure(7, weight=1)
        self._set_auto_report("Sem grelha gerada.")
        return tab

    # -- aba manual ------------------------------------------------------ #
    def _build_manual_tab(self, notebook: ttk.Notebook) -> ttk.Frame:
        tab = ttk.Frame(notebook, padding=10)
        ttk.Label(tab, text="Posições das casas (mm e graus)",
                  style="Section.TLabel").grid(row=0, column=0, columnspan=8,
                                               sticky="w", pady=(0, 6))
        for column, header in enumerate(("Casa",) + AXES):
            ttk.Label(tab, text=header).grid(row=1, column=column, padx=4)

        for index in range(9):
            row, col = divmod(index, 3)
            ttk.Label(tab, text=f"L{row + 1} C{col + 1}").grid(
                row=index + 2, column=0, padx=6, sticky="w")
            self._cell_vars[index] = {}
            existing = self.calibration.cells.get(index, {})
            for column, axis in enumerate(AXES, start=1):
                var = tk.StringVar(value=_fmt(existing.get(axis)))
                ttk.Entry(tab, textvariable=var, width=10).grid(
                    row=index + 2, column=column, padx=3, pady=1)
                self._cell_vars[index][axis] = var

        ttk.Label(tab, text="Altura de aproximação (mm)").grid(
            row=11, column=0, columnspan=3, sticky="w", padx=6, pady=(10, 2))
        self.approach_var = tk.StringVar(
            value=_fmt(self.calibration.approach_height))
        ttk.Entry(tab, textvariable=self.approach_var, width=10).grid(
            row=11, column=3, sticky="w")
        ttk.Label(tab, text="Velocidade (mm/s)").grid(
            row=12, column=0, columnspan=3, sticky="w", padx=6, pady=2)
        self.velocity_var = tk.StringVar(value=_fmt(self.calibration.velocity))
        ttk.Entry(tab, textvariable=self.velocity_var, width=10).grid(
            row=12, column=3, sticky="w")
        return tab

    # -- aba garra ------------------------------------------------------- #
    def _build_gripper_tab(self, notebook: ttk.Notebook) -> ttk.Frame:
        tab = ttk.Frame(notebook, padding=10)
        ttk.Label(tab, text="Pontos de recolha das peças (mm e graus)",
                  style="Section.TLabel").grid(row=0, column=0, columnspan=8,
                                               sticky="w", pady=(0, 6))
        for row, symbol in enumerate(("X", "O"), start=1):
            ttk.Label(tab, text=f"Recolha {symbol}").grid(
                row=row, column=0, padx=6, sticky="w")
            self._pickup_vars[symbol] = {}
            existing = self.calibration.pickup.get(symbol, {})
            for column, axis in enumerate(AXES, start=1):
                var = tk.StringVar(value=_fmt(existing.get(axis)))
                ttk.Entry(tab, textvariable=var, width=10).grid(
                    row=row, column=column, padx=3, pady=2)
                self._pickup_vars[symbol][axis] = var

        ttk.Label(tab, text="Altura de largar (mm acima da casa)").grid(
            row=3, column=0, columnspan=3, sticky="w", padx=6, pady=(10, 2))
        self.release_var = tk.StringVar(
            value=_fmt(self.calibration.release_height))
        ttk.Entry(tab, textvariable=self.release_var, width=10).grid(
            row=3, column=3, sticky="w")
        ttk.Label(tab, text="DOUT da garra (vazio = sem garra)").grid(
            row=4, column=0, columnspan=3, sticky="w", padx=6, pady=2)
        self.dout_var = tk.StringVar(
            value="" if self.calibration.gripper_dout is None
            else str(self.calibration.gripper_dout))
        ttk.Entry(tab, textvariable=self.dout_var, width=10).grid(
            row=4, column=3, sticky="w")

        ttk.Label(
            tab,
            text=("Sem DOUT a colocação é recusada. A altura de largar tem de "
                  "ser menor que a de aproximação. Estes valores só são usados "
                  "quando marcares 'Colocar peças com garra'."),
            style="Muted.TLabel", wraplength=760, justify="left").grid(
            row=6, column=0, columnspan=8, sticky="w", padx=6, pady=(14, 0))
        return tab

    # ------------------------------------------------------------------ #
    # Cantos automáticos                                                  #
    # ------------------------------------------------------------------ #
    def _update_corner_hint(self) -> None:
        filled = sum(1 for key in CORNER_KEYS
                     if all(self._corner_vars[key][axis].get().strip()
                            for axis in AXES))
        text = f"{filled}/4 cantos preenchidos"
        if filled == 4:
            text += " — pronto a gerar"
        elif self._corners_derived:
            text += " (derivados das casas atuais)"
        self.generate_label.configure(
            text=text,
            foreground="#4fd48b" if filled == 4 else config.COLOR_MUTED)

    def _capture_corner(self, key: str) -> None:
        try:
            position = capture_current_position(self.controller)
        except Exception as exc:                       # erro nunca silencioso
            self._set_status(f"ERRO ao ler a posição: {exc}")
            self.generate_label.configure(text=f"ERRO: {exc}",
                                          foreground="#ff7b7b")
            return
        for axis in AXES:
            self._corner_vars[key][axis].set(_fmt(position[axis]))
        self._update_corner_hint()
        self._set_status(
            f"{CORNER_LABELS[key]}: posição atual lida "
            f"({position['x']:.1f}, {position['y']:.1f}, "
            f"{position['z']:.1f}). Nada foi movido.\n"
            "Repete nos restantes cantos e clica 'Gerar 9 casas'.")

    def _clear_corners(self) -> None:
        for variables in self._corner_vars.values():
            for var in variables.values():
                var.set("")
        self._auto_corners = None
        self._auto_report = None
        self._corners_derived = False
        self._update_corner_hint()
        self._set_auto_report("Sem grelha gerada.")

    def _corners_from_entries(self) -> CornerSet:
        values: dict[str, dict[str, float]] = {}
        for key in CORNER_KEYS:
            row = {axis: _number(self._corner_vars[key][axis].get(),
                                 f"{CORNER_LABELS[key]} {axis}")
                   for axis in AXES}
            values[key] = row
        return CornerSet(**values)

    def _generate(self) -> None:
        try:
            corners = self._corners_from_entries()
            approach = _number(self.approach_var.get(), "altura de aproximação")
            velocity = _number(self.velocity_var.get(), "velocidade")
        except CalibrationError as exc:
            self._generate_failed(str(exc))
            return

        try:
            report = analyse(corners, safety=self.safety,
                             approach_height=approach, velocity=velocity)
        except Exception as exc:                       # nunca falhar em silêncio
            self._generate_failed(f"{type(exc).__name__}: {exc}")
            return

        self._auto_corners = corners
        self._auto_report = report
        self._corners_derived = False
        for index, pos in report.cells.items():
            for axis in AXES:
                self._cell_vars[index][axis].set(_fmt(pos[axis]))
        self._fill_preview(report)
        lines = report.lines()
        if report.problems:
            lines.append("")
            lines.append("Corrige os cantos: há casas fora dos limites de "
                         "segurança. Nada foi guardado.")
            self.generate_label.configure(
                text=f"9 casas geradas, mas {len(report.problems)} erro(s)",
                foreground="#ff7b7b")
        else:
            lines.append("")
            lines.append("Casas copiadas para a aba Manual. Revê e clica "
                         "'Guardar tudo' quando estiverem certas.")
            self.generate_label.configure(
                text="9 casas geradas — revê na aba Manual",
                foreground="#4fd48b")
            self.notebook.select(self.manual_tab)
        self._set_auto_report("\n".join(lines))
        self._set_status("\n".join(lines))

    def _generate_failed(self, message: str) -> None:
        self._set_status(f"ERRO: {message}")
        self.generate_label.configure(text=f"ERRO: {message}",
                                      foreground="#ff7b7b")
        self.bell()

    def _fill_preview(self, report: GridReport) -> None:
        for item in self.preview.get_children():
            self.preview.delete(item)
        for index, pos in sorted(report.cells.items()):
            row, col = divmod(index, 3)
            self.preview.insert(
                "", "end",
                values=(f"L{row + 1} C{col + 1}",) + tuple(
                    f"{pos[axis]:.1f}" for axis in AXES))

    # ------------------------------------------------------------------ #
    # Recolha e gravação                                                  #
    # ------------------------------------------------------------------ #
    def _collect(self) -> BoardCalibration:
        calibration = BoardCalibration(
            approach_height=_number(self.approach_var.get(),
                                    "altura de aproximação"),
            velocity=_number(self.velocity_var.get(), "velocidade"),
            release_height=_number(self.release_var.get(), "altura de largar"),
            home=dict(self.calibration.home),
            corners={key: dict(pos)
                     for key, pos in self.calibration.corners.items()},
        )
        dout_text = str(self.dout_var.get()).strip()
        if dout_text:
            try:
                calibration.gripper_dout = int(dout_text)
            except ValueError as exc:
                raise CalibrationError(
                    f"DOUT inválido: {dout_text!r}") from exc

        for index in range(9):
            values = {axis: self._cell_vars[index][axis].get().strip()
                      for axis in AXES}
            if not any(values.values()):
                continue
            if not all(values.values()):
                raise CalibrationError(
                    f"casa {index}: preenche as 6 coordenadas ou deixa a "
                    "linha vazia")
            row, col = divmod(index, 3)
            calibration.set_cell(row, col, {
                axis: _number(value, f"casa {index} {axis}")
                for axis, value in values.items()})

        for symbol in ("X", "O"):
            values = {axis: self._pickup_vars[symbol][axis].get().strip()
                      for axis in AXES}
            if not any(values.values()):
                continue
            if not all(values.values()):
                raise CalibrationError(
                    f"recolha {symbol}: preenche as 6 coordenadas ou deixa "
                    "a linha vazia")
            calibration.set_pickup(symbol, {
                axis: _number(value, f"recolha {symbol} {axis}")
                for axis, value in values.items()})
        return calibration

    def _problems(self, calibration: BoardCalibration) -> list[str]:
        problems: list[str] = []
        if not (config.MIN_VELOCITY <= calibration.velocity
                <= config.MAX_VELOCITY):
            problems.append(
                f"velocidade {calibration.velocity:g} fora de "
                f"[{config.MIN_VELOCITY:g}, {config.MAX_VELOCITY:g}] mm/s")
        if calibration.approach_height <= 0:
            problems.append("altura de aproximação tem de ser > 0")
        if calibration.release_height >= calibration.approach_height:
            problems.append("altura de largar tem de ser menor que a de "
                            "aproximação")
        if calibration.gripper_dout is not None and not (
                0 <= calibration.gripper_dout <= config.DOUT_MAX):
            problems.append(f"DOUT {calibration.gripper_dout} fora de "
                            f"0..{config.DOUT_MAX}")

        for index, pos in sorted(calibration.cells.items()):
            try:
                self.safety.validate_target(pos, calibration.velocity)
                approach = dict(pos)
                approach["z"] = pos["z"] + calibration.approach_height
                self.safety.validate_target(approach, calibration.velocity)
            except SafetyError as exc:
                problems.append(f"casa {index}: {exc}")
        for symbol, pos in sorted(calibration.pickup.items()):
            try:
                self.safety.validate_target(pos, calibration.velocity)
                approach = dict(pos)
                approach["z"] = pos["z"] + calibration.approach_height
                self.safety.validate_target(approach, calibration.velocity)
            except SafetyError as exc:
                problems.append(f"recolha {symbol}: {exc}")
        return problems

    def _validate_clicked(self) -> None:
        try:
            calibration = self._collect()
        except CalibrationError as exc:
            self._set_status(f"ERRO: {exc}")
            return
        problems = self._problems(calibration)
        lines: list[str] = []
        if self._auto_report is not None:
            lines.extend(self._auto_report.lines())
            lines.append("")
        if problems:
            lines.append("ERRO — corrige antes de guardar:")
            lines.extend(f"  • {problem}" for problem in problems)
        else:
            lines.append(
                f"OK — {len(calibration.cells)}/9 casas e "
                f"{len(calibration.pickup)}/2 recolhas válidas. "
                "Nada foi enviado ao robô.")
        self._set_status("\n".join(lines))

    def _save(self) -> None:
        try:
            calibration = self._collect()
        except CalibrationError as exc:
            self._set_status(f"ERRO: {exc}")
            return
        problems = self._problems(calibration)
        if problems:
            self._set_status("ERRO — nada foi guardado:\n" + "\n".join(
                f"  • {problem}" for problem in problems))
            return
        if self._auto_corners is not None:
            calibration.corners = self._auto_corners.as_dict()
        try:
            calibration.save()
        except Exception as exc:                       # erro nunca silencioso
            self._set_status(f"ERRO ao guardar: {exc}")
            return
        self.calibration = calibration
        if self._on_saved is not None:
            self._on_saved(calibration)
        self._set_status(
            "Guardado em data/calibration.json.\n"
            f"  casas: {len(calibration.cells)}/9 · "
            f"recolhas: {len(calibration.pickup)}/2 · "
            f"DOUT: {calibration.gripper_dout if calibration.gripper_dout is not None else '—'}\n"
            "Nenhum movimento executado.")

    # ------------------------------------------------------------------ #
    def _set_status(self, text: str) -> None:
        self.status.configure(state="normal")
        self.status.delete("1.0", "end")
        self.status.insert("1.0", text)
        self.status.configure(state="disabled")

    def _set_auto_report(self, text: str) -> None:
        self.auto_report_text.configure(state="normal")
        self.auto_report_text.delete("1.0", "end")
        self.auto_report_text.insert("1.0", text)
        self.auto_report_text.configure(state="disabled")


__all__ = ["RobotCalibrationDialog"]
