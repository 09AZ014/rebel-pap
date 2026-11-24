r"""
rebel_ai.voice — voz para texto, de forma modular e opcional.
============================================================
microfone → speech-to-text → texto → (mesma validação que o texto escrito)

Reutiliza o contrato e a validação do SafetyController — a voz NUNCA controla
o robô diretamente.

Dependências opcionais (só se usar voz):
    py -m pip install SpeechRecognition pyaudio

Nota Windows/Python 3.14: se o PyAudio não tiver wheel, instale com:
    py -m pip install pipwin && py -m pipwin install pyaudio
(ou use o motor "sphinx" offline, sem chave de API).
"""

from __future__ import annotations

from rebel_ai.config import VOICE_ENGINE, VOICE_TIMEOUT, VOICE_PHRASE_LIMIT, VOICE_CALIBRATE


class VoiceError(RuntimeError):
    """Falha de reconhecimento de voz (não é erro do robô)."""


class VoiceInput:
    """Envolve SpeechRecognition; erro de import/report é VoiceError."""

    def __init__(self, engine: str = VOICE_ENGINE):
        self.engine = engine
        self._recognizer = None
        self._micro = None

    def start(self) -> None:
        try:
            import speech_recognition as sr  # import tardio: só em modo voz
        except ImportError as exc:
            raise VoiceError(
                "SpeechRecognition não instalado. Instale com:\n"
                "    py -m pip install SpeechRecognition pyaudio") from exc
        try:
            self._recognizer = sr.Recognizer()
            self._micro = sr.Microphone()
            # Calibração de ruído ambiente (1 frase por arranque)
            with self._micro as source:
                self._recognizer.adjust_for_ambient_noise(
                    source, duration=VOICE_CALIBRATE)
        except OSError as exc:
            raise VoiceError(f"microfone indisponível: {exc}") from exc
        except Exception as exc:
            raise VoiceError(f"falha ao iniciar microfone: {exc}") from exc

    def listen_once(self) -> str:
        """Grava uma frase e devolve o texto reconhecido. VoiceError se falhar."""
        if self._recognizer is None or self._micro is None:
            raise VoiceError("voz não iniciada (chame start() primeiro)")
        try:
            with self._micro as source:
                print("[VOICE] A ouvir...")
                audio = self._recognizer.listen(
                    source, timeout=VOICE_TIMEOUT,
                    phrase_time_limit=VOICE_PHRASE_LIMIT)
        except OSError as exc:
            raise VoiceError(f"erro de microfone: {exc}") from exc
        try:
            if self.engine == "sphinx":
                text = self._recognizer.recognize_sphinx(audio)
            else:
                # Google Web Speech API (gratuita, sem chave; exige internet)
                text = engine_google(self._recognizer, audio)
        except Exception as exc:  # sr.UnknownValueError, sr.RequestError, ...
            raise VoiceError(f"não entendi a fala: {exc}") from exc
        text = (text or "").strip()
        if not text:
            raise VoiceError("silêncio — nada reconhecido")
        print(f"[VOICE] Texto: \"{text}\"")
        return text


def engine_google(recognizer, audio) -> str:
    """Google Web Speech (default do SpeechRecognition)."""
    return recognizer.recognize_google(audio, language="pt-PT")


def voice_available() -> tuple[bool, str]:
    """(disponível, mensagem) — para o arranque do assistente."""
    try:
        import speech_recognition  # noqa: F401
        return True, "SpeechRecognition OK"
    except ImportError:
        return (False,
                "SpeechRecognition não instalado — modo voz indisponível "
                "(py -m pip install SpeechRecognition pyaudio)")
