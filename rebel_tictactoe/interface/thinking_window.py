r"""
rebel_tictactoe.interface.thinking_window — janela de raciocínio do Ollama.
==========================================================================
Mostra o pedido enviado, o campo `thinking` devolvido pelo modelo (quando
existe) e a resposta final. É uma janela auxiliar, não bloqueante.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .. import config


class OllamaThinkingWindow(tk.Toplevel):
    """Janela de leitura do thinking produzido pelo modelo Ollama."""

    def __init__(self, master) -> None:
        super().__init__(master)
        self.title("Ollama — Thinking e prompt da IA")
        self.configure(bg=config.COLOR_BG)
        self.geometry("820x600")
        self.minsize(560, 320)
        self.transient(master)

        header = ttk.Frame(self, padding=(14, 12, 14, 4))
        header.pack(fill="x")
        ttk.Label(header, text="Thinking e prompt da IA",
                  style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text="Prompt de sistema (funções/regras), prompt da jogada, "
                 "raciocínio devolvido pelo Ollama e resposta final. Modelos "
                 "sem thinking mostram o prompt e a resposta.",
            style="Muted.TLabel", wraplength=780, justify="left").pack(
                anchor="w", pady=(2, 0))

        body = ttk.Frame(self, padding=(14, 6, 14, 6))
        body.pack(fill="both", expand=True)
        self.text = tk.Text(
            body, bg=config.COLOR_PANEL, fg=config.COLOR_TEXT,
            insertbackground=config.COLOR_TEXT,
            selectbackground=config.COLOR_ACCENT,
            selectforeground="#08101c", relief="flat", wrap="word",
            font=("Consolas", 9), state="disabled", padx=10, pady=8)
        scrollbar = ttk.Scrollbar(body, orient="vertical",
                                  command=self.text.yview)
        self.text.configure(yscrollcommand=scrollbar.set)
        self.text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        footer = ttk.Frame(self, padding=(14, 0, 14, 12))
        footer.pack(fill="x")
        ttk.Label(footer,
                  text="O histórico mantém-se ao fechar e reabrir esta janela.",
                  style="Muted.TLabel").pack(side="left")
        ttk.Button(footer, text="Fechar", command=self.hide).pack(side="right")

        self.protocol("WM_DELETE_WINDOW", self.hide)

    def set_text(self, text: str) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        if text:
            self.text.insert("1.0", text)
        self.text.configure(state="disabled")
        self.text.see("end")

    def append(self, text: str) -> None:
        self.text.configure(state="normal")
        if self.text.get("1.0", "end-1c").strip():
            self.text.insert("end", "\n\n")
        self.text.insert("end", text)
        self.text.configure(state="disabled")
        self.text.see("end")

    def show(self) -> None:
        self.deiconify()
        self.lift()
        self.focus_set()

    def hide(self) -> None:
        self.withdraw()


__all__ = ["OllamaThinkingWindow"]
