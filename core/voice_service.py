"""
Voice I/O for NOVA — fast neural TTS (Edge), microphone STT, optional wake word.
Optional dependencies: edge-tts, SpeechRecognition, PyAudio, pvporcupine.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import re
import tempfile
from pathlib import Path

import time

from PyQt6.QtCore import QObject, QThread, pyqtSignal, QUrl
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer

from core.config import Config

logger = logging.getLogger("nova.voice")

_HEY_NOVA_WAKE = re.compile(r"^(?:(hey|hi|hay|hello|yo)\s+)?nova\b", re.I)


def strip_for_tts(text: str) -> str:
    """Strip markdown/HTML for natural speech."""
    if not text:
        return ""
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    t = re.sub(r"`(.+?)`", r"\1", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _normalize_wake_text(text: str) -> str:
    """Normalize recognition output before wake phrase matching."""
    t = (text or "").strip().lower()
    t = t.replace("no va", "nova")
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


class EdgeSynthWorker(QThread):
    """Generate MP3 with Microsoft Edge neural TTS (runs off the UI thread)."""

    ready = pyqtSignal(str)  # path to temp mp3
    failed = pyqtSignal(str)

    def __init__(self, text: str, voice: str, rate: str):
        super().__init__()
        self._text = text
        self._voice = voice
        self._rate = rate

    def run(self):
        try:
            import edge_tts
        except ImportError:
            self.failed.emit("Install edge-tts: pip install edge-tts")
            return
        path = ""
        try:
            path = tempfile.mktemp(suffix=".mp3")
            communicate = edge_tts.Communicate(
                self._text,
                voice=self._voice,
                rate=self._rate,
                pitch=Config.VOICE_EDGE_PITCH,
            )

            async def _save():
                await communicate.save(path)

            asyncio.run(_save())
            self.ready.emit(path)
        except Exception as e:
            logger.exception("edge-tts failed")
            if path and Path(path).exists():
                try:
                    Path(path).unlink(missing_ok=True)
                except OSError:
                    pass
            self.failed.emit(str(e))


class ListenWorker(QThread):
    """Speech-to-text via microphone."""

    transcript = pyqtSignal(str)
    failed = pyqtSignal(str)

    def run(self):
        try:
            import speech_recognition as sr
        except ImportError:
            self.failed.emit(
                "Install SpeechRecognition and PyAudio: pip install SpeechRecognition PyAudio"
            )
            return
        r = sr.Recognizer()
        r.dynamic_energy_threshold = True
        try:
            with sr.Microphone() as source:
                r.adjust_for_ambient_noise(source, duration=0.35)
                audio = r.listen(
                    source,
                    timeout=Config.VOICE_LISTEN_TIMEOUT_SEC,
                    phrase_time_limit=Config.VOICE_PHRASE_MAX_SEC,
                )
        except sr.WaitTimeoutError:
            self.failed.emit("__timeout__")
            return
        except OSError as e:
            self.failed.emit(f"Microphone error: {e}")
            return
        try:
            text = r.recognize_google(audio)
            if text and text.strip():
                self.transcript.emit(text.strip())
            else:
                self.failed.emit("__empty__")
        except sr.UnknownValueError:
            self.failed.emit("__unknown__")
        except sr.RequestError as e:
            self.failed.emit(f"Speech service: {e}")


class PorcupineWakeWorker(QThread):
    """
    Picovoice Porcupine wake word (e.g. 'computer').
    Requires PORCUPINE_ACCESS_KEY in .env and pvporcupine + PyAudio.
    """

    wake = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._stop = False
        self._stream = None
        self._pa = None
        self._last_wake_at = 0.0
        self._last_wake_at = 0.0
        self._porcupine = None

    def stop_loop(self):
        self._stop = True

    def run(self):
        if not Config.PORCUPINE_ACCESS_KEY:
            return
        try:
            pvporcupine = importlib.import_module("pvporcupine")
            pyaudio = importlib.import_module("pyaudio")
            import struct
        except ImportError:
            logger.warning("Wake word: install pvporcupine and PyAudio")
            return

        try:
            self._porcupine = pvporcupine.create(
                access_key=Config.PORCUPINE_ACCESS_KEY,
                keywords=[Config.PORCUPINE_KEYWORD],
            )
        except Exception as e:
            logger.error("Porcupine init failed: %s", e)
            return

        self._pa = pyaudio.PyAudio()
        self._stream = None
        for _ in range(5):
            if self._stop:
                break
            try:
                self._stream = self._pa.open(
                    rate=self._porcupine.sample_rate,
                    channels=1,
                    format=pyaudio.paInt16,
                    input=True,
                    frames_per_buffer=self._porcupine.frame_length,
                )
                break
            except Exception as e:
                logger.warning(f"Porcupine mic busy, retrying... {e}")
                time.sleep(0.5)

        if self._stream is None:
            logger.error("Porcupine failed to open mic.")
            self._pa.terminate()
            self._pa = None
            return

        try:
            while not self._stop:
                try:
                    pcm = self._stream.read(
                        self._porcupine.frame_length, exception_on_overflow=False
                    )
                except OSError:
                    break
                pcm = struct.unpack_from("h" * self._porcupine.frame_length, pcm)
                idx = self._porcupine.process(pcm)
                if idx >= 0:
                    self.wake.emit()
                    time.sleep(0.65)
        finally:
            if self._stream is not None:
                try:
                    self._stream.close()
                except OSError:
                    pass
                self._stream = None
            if self._pa is not None:
                self._pa.terminate()
                self._pa = None
            if self._porcupine is not None:
                try:
                    self._porcupine.delete()
                except Exception:
                    pass
                self._porcupine = None


class OpenWakeWordWakeWorker(QThread):
    """
    Local wake via OpenWakeWord (no account). Set OPENWAKEWORD_MODEL, e.g. hey_mycroft.
    """

    wake = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._stop = False
        self._stream = None
        self._pa = None
        self._model = None

    def stop_loop(self):
        self._stop = True

    def run(self):
        try:
            np = importlib.import_module("numpy")
            pyaudio = importlib.import_module("pyaudio")
            Model = importlib.import_module("openwakeword.model").Model
            oww_utils = importlib.import_module("openwakeword.utils")
        except ImportError:
            logger.warning(
                "OpenWakeWord: pip install openwakeword onnxruntime numpy PyAudio"
            )
            return

        try:
            oww_utils.download_models()
        except Exception as e:
            logger.warning("OpenWakeWord model download: %s", e)

        model_id = (Config.OPENWAKEWORD_MODEL or "hey_jarvis").strip()
        inference = (Config.OPENWAKEWORD_INFERENCE or "onnx").strip().lower()
        if inference not in ("onnx", "tflite"):
            inference = "onnx"

        try:
            self._model = Model(
                wakeword_models=[model_id],
                inference_framework=inference,
            )
        except Exception as e:
            logger.error(
                "OpenWakeWord failed to load model %r (%s). "
                "Try OPENWAKEWORD_MODEL=hey_mycroft or alexa in .env",
                model_id,
                e,
            )
            return

        chunk = 1280
        rate = 16000
        self._pa = pyaudio.PyAudio()
        self._stream = None
        for _ in range(5):
            if self._stop:
                break
            try:
                self._stream = self._pa.open(
                    format=pyaudio.paInt16,
                    channels=1,
                    rate=rate,
                    input=True,
                    frames_per_buffer=chunk,
                )
                break
            except Exception as e:
                logger.warning(f"OpenWakeWord mic busy, retrying... {e}")
                time.sleep(0.5)
                
        if self._stream is None:
            logger.error("OpenWakeWord failed to open mic.")
            self._pa.terminate()
            self._pa = None
            return

        threshold = Config.OPENWAKEWORD_THRESHOLD
        try:
            while not self._stop:
                try:
                    raw = self._stream.read(chunk, exception_on_overflow=False)
                except OSError:
                    break
                audio = np.frombuffer(raw, dtype=np.int16)
                self._model.predict(audio)
                for name in self._model.prediction_buffer:
                    scores = list(self._model.prediction_buffer[name])
                    if scores and scores[-1] >= threshold:
                        self.wake.emit()
                        time.sleep(0.65)
                        break
        finally:
            if self._stream is not None:
                try:
                    self._stream.close()
                except OSError:
                    pass
                self._stream = None
            if self._pa is not None:
                self._pa.terminate()
                self._pa = None
            self._model = None


def _pcm_chunk_rms(raw: bytes) -> float:
    import numpy as np

    a = np.frombuffer(raw, dtype=np.int16)
    if a.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(a.astype(np.float64) ** 2)))


class PhraseHeyNovaWakeWorker(QThread):
    """
    Listen for “Hey Nova” (or “Hi Nova” / utterance starting with “Nova”).
    Uses simple energy gating + Google speech-to-text (needs network).
    """

    wake = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._stop = False
        self._stream = None
        self._pa = None

    def stop_loop(self):
        self._stop = True

    def run(self):
        try:
            import pyaudio
            import speech_recognition as sr
        except ImportError:
            logger.warning(
                "Phrase wake: pip install SpeechRecognition PyAudio numpy"
            )
            return

        rate = 16000
        chunk_bytes = 2560 * 2  # 2560 samples @ int16 = 160 ms
        min_speech_chunks = max(1, Config.WAKE_PHRASE_MIN_CHUNKS)
        silence_end_chunks = 5
        max_capture_bytes = int(rate * 2 * Config.WAKE_PHRASE_MAX_CAPTURE_SEC)

        self._pa = pyaudio.PyAudio()
        self._stream = None
        for _ in range(6):
            if self._stop:
                break
            try:
                self._stream = self._pa.open(
                    format=pyaudio.paInt16,
                    channels=1,
                    rate=rate,
                    input=True,
                    frames_per_buffer=2560,
                )
                break
            except Exception as e:
                logger.warning("Phrase wake mic busy, retrying... %s", e)
                time.sleep(0.5)

        if self._stream is None:
            logger.error("Phrase wake failed to open mic.")
            if self._pa is not None:
                self._pa.terminate()
            return

        recognizer = sr.Recognizer()
        recognizer.dynamic_energy_threshold = False

        # Calibrate noise floor from first ~3 s of idle mic
        cal: list[float] = []
        try:
            for _ in range(18):
                if self._stop:
                    return
                raw = self._stream.read(2560, exception_on_overflow=False)
                cal.append(_pcm_chunk_rms(raw))
        except OSError:
            return
        cal.sort()
        noise_floor = max(120.0, cal[len(cal) // 2] * 1.15)
        thr = max(
            float(Config.WAKE_PHRASE_RMS_MIN),
            noise_floor * Config.WAKE_PHRASE_NOISE_MULT,
        )

        tail: list[bytes] = []
        capturing = False
        buf = bytearray()
        speech_streak = 0
        silence_run = 0

        try:
            while not self._stop:
                try:
                    raw = self._stream.read(2560, exception_on_overflow=False)
                except OSError:
                    break
                rms = _pcm_chunk_rms(raw)

                if not capturing:
                    tail.append(raw)
                    if len(tail) > 8:
                        tail.pop(0)
                    if rms >= thr:
                        speech_streak += 1
                    else:
                        speech_streak = 0
                    if speech_streak >= min_speech_chunks:
                        capturing = True
                        buf = bytearray(b"".join(tail))
                        speech_streak = 0
                        silence_run = 0
                        tail.clear()
                else:
                    buf.extend(raw)
                    if rms < thr * 0.7:
                        silence_run += 1
                    else:
                        silence_run = 0
                    if silence_run >= silence_end_chunks or len(buf) >= max_capture_bytes:
                        capturing = False
                        speech_streak = 0
                        silence_run = 0
                        self._try_phrase_wake(buf, recognizer, rate)
                        buf.clear()
        finally:
            if self._stream is not None:
                try:
                    self._stream.close()
                except OSError:
                    pass
                self._stream = None
            if self._pa is not None:
                self._pa.terminate()
                self._pa = None

    def _try_phrase_wake(self, buf: bytearray, recognizer, rate: int):
        if len(buf) < rate:  # ~0.5 s
            return
        try:
            import speech_recognition as sr
        except ImportError:
            return
        audio = sr.AudioData(bytes(buf), rate, 2)
        try:
            text = recognizer.recognize_google(audio, language="en-US")
        except sr.UnknownValueError:
            return
        except sr.RequestError as e:
            logger.warning("Phrase wake STT: %s", e)
            time.sleep(1.5)
            return
        if not text:
            return
        t = _normalize_wake_text(text)
        now = time.monotonic()
        if _HEY_NOVA_WAKE.search(t) and (
            now - self._last_wake_at >= Config.WAKE_PHRASE_COOLDOWN_SEC
        ):
            self._last_wake_at = now
            logger.info("Phrase wake matched: %r", text)
            self.wake.emit()
            time.sleep(Config.WAKE_PHRASE_COOLDOWN_SEC)


class VoiceService(QObject):
    """
    Text-to-speech (Edge), listen-once STT, optional wake thread.
    """

    transcript_ready = pyqtSignal(str)
    tts_finished = pyqtSignal()
    tts_error = pyqtSignal(str)
    listen_no_result = pyqtSignal()
    wake_detected = pyqtSignal()

    def __init__(self, parent_window):
        super().__init__(parent_window)
        self._parent = parent_window
        self._player = QMediaPlayer(self)
        self._audio_out = QAudioOutput(self)
        self._player.setAudioOutput(self._audio_out)
        self._player.mediaStatusChanged.connect(self._on_media_status)
        self._last_mp3: str | None = None
        self._playing_audio = False
        self._tts_gen = 0

        self._synth_thread: EdgeSynthWorker | None = None
        self._listen_thread: ListenWorker | None = None
        self._wake_thread: QThread | None = None

        self._listening = False

    def _on_media_status(self, status: QMediaPlayer.MediaStatus):
        if (
            self._playing_audio
            and status == QMediaPlayer.MediaStatus.EndOfMedia
        ):
            self._playing_audio = False
            self._cleanup_last_mp3()
            self.tts_finished.emit()

    def stop_speaking(self):
        self._playing_audio = False
        self._player.stop()
        self._cleanup_last_mp3()

    def is_speaking(self) -> bool:
        return self._playing_audio

    def is_listening(self) -> bool:
        return self._listening

    def _cleanup_last_mp3(self):
        if self._last_mp3:
            try:
                Path(self._last_mp3).unlink(missing_ok=True)
            except OSError:
                pass
            self._last_mp3 = None

    def speak(self, text: str):
        """Speak text asynchronously (neural TTS, tuned for speed + clarity)."""
        plain = strip_for_tts(text)
        if not plain:
            self.tts_finished.emit()
            return
        self.stop_speaking()
        self._tts_gen += 1
        gen = self._tts_gen

        self._synth_thread = EdgeSynthWorker(
            plain,
            voice=Config.VOICE_EDGE_VOICE,
            rate=Config.VOICE_EDGE_RATE,
        )
        self._synth_thread.ready.connect(
            lambda p, g=gen: self._play_mp3(p, g)
        )
        self._synth_thread.failed.connect(self._on_tts_fail)
        self._synth_thread.start()

    def _on_tts_fail(self, msg: str):
        self.tts_error.emit(msg)
        self.tts_finished.emit()

    def _play_mp3(self, path: str, gen: int):
        if gen != self._tts_gen:
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                pass
            return
        self._cleanup_last_mp3()
        self._last_mp3 = path
        self._playing_audio = True
        self._player.setSource(QUrl.fromLocalFile(str(Path(path).resolve())))
        self._player.play()

    def listen_once(self):
        """Record from default mic and emit transcript_ready when done."""
        if self._listening:
            return
        self.stop_wake()
        self._listening = True
        self._listen_thread = ListenWorker()
        self._listen_thread.transcript.connect(self._on_transcript)
        self._listen_thread.finished.connect(self._listen_done)
        self._listen_thread.failed.connect(self._on_listen_failed)
        self._listen_thread.start()

    def _listen_done(self):
        self._listening = False

    def _on_transcript(self, text: str):
        self.transcript_ready.emit(text)

    def _on_listen_failed(self, err: str):
        self._listening = False
        if err in ("__timeout__", "__unknown__", "__empty__"):
            self.listen_no_result.emit()
        else:
            self.tts_error.emit(err)

    def start_wake(self):
        if self._listening or self._playing_audio:
            return
        self.stop_wake()
        engine = Config.effective_wake_engine()
        if engine == "porcupine":
            self._wake_thread = PorcupineWakeWorker()
        elif engine == "openwakeword":
            self._wake_thread = OpenWakeWordWakeWorker()
        elif engine == "phrase":
            self._wake_thread = PhraseHeyNovaWakeWorker()
        else:
            logger.info("Wake word engine is off")
            return
        self._wake_thread.wake.connect(self.wake_detected.emit)
        self._wake_thread.start()

    def stop_wake(self):
        if self._wake_thread:
            self._wake_thread.stop_loop()
            self._wake_thread.wait(3000)
            self._wake_thread = None

    def cleanup(self):
        self.stop_speaking()
        self.stop_wake()
        if self._listen_thread and self._listen_thread.isRunning():
            self._listen_thread.terminate()
            self._listen_thread.wait(1000)
