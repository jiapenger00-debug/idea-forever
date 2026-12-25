"""通义（DashScope）实时语音识别：边说边出字。

用 DashScope Python SDK 的 Recognition（paraformer-realtime-v2），WebSocket 双向流式。
和 asr.LiveTranscriber 提供同一套接口（snapshot / load_model / start / stop / last_recording），
Api 按设置里的 asr_engine 选用。
"""

from __future__ import annotations

import logging
import threading

import numpy as np

from . import config

SAMPLE_RATE = 16000
MODEL = "paraformer-realtime-v2"
MAX_RECORDING_SECONDS = 120

STATE_IDLE = "idle"
STATE_READY = "ready"
STATE_RECORDING = "recording"
STATE_ERROR = "error"

logger = logging.getLogger("idea_forever.asr_qwen")


class QwenTranscriber:
    SOURCE_NAME = "qwen"

    def __init__(self, language: str = "zh") -> None:
        self.language = language
        self._lock = threading.Lock()
        self._recognition = None
        self._stream = None
        self._state = STATE_IDLE
        self._error = ""
        self._note = ""
        self._text = ""
        self._final_text = ""
        self._partial_text = ""
        self._release = False
        self._recording_chunks: list[np.ndarray] = []

    # ---------- 与 LiveTranscriber 对齐的接口 ----------

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "state": self._state,
                "text": self._text,
                "error": self._error,
                "note": self._note,
            }

    def load_model(self, model_name: str | None = None) -> bool:
        """通义实时识别不需要下载模型：检查 SDK 与 Key 即可。"""
        api_key = config.get_dashscope_key()
        if not api_key:
            with self._lock:
                self._state = STATE_ERROR
                self._error = "还没有配置 DashScope API Key（通义实时识别需要）"
            return False
        try:
            import dashscope

            dashscope.api_key = api_key
        except ImportError as exc:
            with self._lock:
                self._state = STATE_ERROR
                self._error = f"缺少 dashscope 包（pip install dashscope）：{exc}"
            return False

        with self._lock:
            self._state = STATE_READY
            self._error = ""
            self._note = ""
        return True

    def start(self, on_final=None) -> tuple[bool, str]:  # noqa: ANN001
        with self._lock:
            if self._state == STATE_RECORDING:
                return False, "正在录音"

        api_key = config.get_dashscope_key()
        if not api_key:
            message = "还没有配置 DashScope API Key（通义实时识别需要）"
            with self._lock:
                self._state = STATE_ERROR
                self._error = message
            return False, message

        try:
            import dashscope
            from dashscope.audio.asr import Recognition, RecognitionCallback
            import sounddevice as sd
        except ImportError as exc:
            message = f"缺少依赖：{exc}"
            with self._lock:
                self._state = STATE_ERROR
                self._error = message
            return False, message

        dashscope.api_key = api_key
        transcriber = self

        class _Callback(RecognitionCallback):
            def on_open(self) -> None:
                logger.info("通义实时识别已连接")

            def on_event(self, result) -> None:  # noqa: ANN001
                transcriber._handle_event(result)

            def on_complete(self) -> None:
                logger.info("通义实时识别完成")

            def on_error(self, result) -> None:  # noqa: ANN001
                transcriber._handle_error(result)

            def on_close(self) -> None:
                logger.info("通义实时识别已关闭")

        with self._lock:
            self._text = ""
            self._final_text = ""
            self._partial_text = ""
            self._error = ""
            self._note = ""
            self._recording_chunks = []

        try:
            recognition = Recognition(
                model=MODEL,
                callback=_Callback(),
                format="pcm",
                sample_rate=SAMPLE_RATE,
                language_hints=[self.language],
            )
            recognition.start()
        except Exception as exc:  # noqa: BLE001
            message = f"通义实时识别启动失败：{exc}"
            with self._lock:
                self._state = STATE_ERROR
                self._error = message
            return False, message

        try:
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                callback=self._audio_callback,
            )
            stream.start()
        except Exception as exc:  # noqa: BLE001
            try:
                recognition.stop()
            except Exception:  # noqa: BLE001
                pass
            message = (
                f"麦克风打不开：{exc}。"
                "请检查 Windows「设置 → 隐私和安全性 → 麦克风」是否允许桌面应用使用麦克风。"
            )
            with self._lock:
                self._state = STATE_ERROR
                self._error = message
            return False, message

        with self._lock:
            self._recognition = recognition
            self._stream = stream
            self._state = STATE_RECORDING
        return True, ""

    def stop(self) -> str:
        with self._lock:
            if self._state != STATE_RECORDING:
                return self._text
            stream = self._stream
            self._stream = None
            recognition = self._recognition
            self._recognition = None

        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:  # noqa: BLE001
                pass

        if recognition is not None:
            try:
                recognition.stop()  # 阻塞到 on_complete / on_error
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    self._note = f"停止识别时出错：{exc}"

        with self._lock:
            self._state = STATE_READY
            return self._text.strip()

    def last_recording(self) -> np.ndarray:
        with self._lock:
            chunks = list(self._recording_chunks)
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(chunks)

    # ---------- 内部 ----------

    def _audio_callback(self, indata, frames, time_info, status) -> None:  # noqa: ANN001
        mono = indata[:, 0].copy()
        with self._lock:
            total = sum(chunk.size for chunk in self._recording_chunks)
            if total < MAX_RECORDING_SECONDS * SAMPLE_RATE:
                self._recording_chunks.append(mono)
            recognition = self._recognition
        if recognition is None:
            return
        pcm = (np.clip(mono, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
        try:
            recognition.send_audio_frame(pcm)
        except Exception as exc:  # noqa: BLE001
            logger.warning("发送音频帧失败：%s", exc)

    def _handle_event(self, result) -> None:  # noqa: ANN001
        try:
            sentence = result.get_sentence()
        except Exception:  # noqa: BLE001
            sentence = None
        if isinstance(sentence, list):
            sentence = sentence[-1] if sentence else None
        if not isinstance(sentence, dict):
            return

        text = str(sentence.get("text") or "").strip()
        ended = bool(sentence.get("sentence_end"))
        with self._lock:
            if ended:
                self._final_text = (self._final_text + text).strip()
                self._partial_text = ""
                self._text = self._final_text
            else:
                self._partial_text = text
                self._text = (self._final_text + text).strip()

    def _handle_error(self, result) -> None:  # noqa: ANN001
        message = ""
        try:
            message = str(result.get("message") or result.get("error") or result)
        except Exception:  # noqa: BLE001
            message = str(result)
        logger.warning("通义实时识别出错：%s", message)
        with self._lock:
            self._error = f"通义实时识别出错：{message}"
            if self._state == STATE_RECORDING:
                self._state = STATE_ERROR
