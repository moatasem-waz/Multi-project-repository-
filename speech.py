import logging
import threading
import numpy as np
from faster_whisper import WhisperModel
from app.config import settings

log = logging.getLogger(__name__)

class SpeechEngine:
    def __init__(self):
        self._model = None
        self._lock = threading.Lock()

    def load(self):
        if self._model is None:
            with self._lock:
                if self._model is None:
                    log.info("Loading faster-whisper model: %s", settings.whisper_model)
                    self._model = WhisperModel(
                        settings.whisper_model,
                        device=settings.whisper_device,
                        compute_type=settings.whisper_compute_type,
                    )
        return self._model

    def transcribe_pcm16(self, raw: bytes) -> str:
        if len(raw) < 3200:
            return ""
        audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if audio.size == 0:
            return ""
        model = self.load()
        segments, _ = model.transcribe(
            audio,
            language=settings.source_language,
            beam_size=3,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        return " ".join(s.text.strip() for s in segments).strip()

speech_engine = SpeechEngine()
