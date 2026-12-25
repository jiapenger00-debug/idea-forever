"""DeepSeek 实时版：边说边分段上传，准确实时出字。

用 /v1/tools/asr（非流式）按停顿/固定长度切段，每段上传后立刻并入文本，
效果接近实时，文字质量与定稿一致。不需要本地 Whisper 模型。
"""

from __future__ import annotations

import logging
import threading
import time

import numpy as np

from . import asr_cloud, config

SAMPLE_RATE = 16000
MIN_COMMIT_SECONDS = 1.2       # 至少攒这么久才提交一段
FORCE_COMMIT_SECONDS = 7.0     # 一直没停顿就按这个长度硬切
MAX_RECORDING_SECONDS = 120
TICK_SECONDS = 0.6

SILENCE_RMS = 0.01
SILENCE_WINDOW_SECONDS = 0.1
SILENCE_MIN_WINDOWS = 4
SILENCE_TAIL_GUARD_SECONDS = 1.0

STATE_IDLE = "idle"
STATE_READY = "ready"
STATE_RECORDING = "recording"
STATE_ERROR = "error"

logger = logging.getLogger("idea_forever.asr_deepseek")


def find_silence_cut(audio: np.ndarray) -> int | None:
    """在音频里找最后一段足够长的静音，返回切点（样本下标）。找不到返回 None。"""
    window = int(SILENCE_WINDOW_SECONDS * SAMPLE_RATE)
    usable_end = audio.size - int(SILENCE_TAIL_GUARD_SECONDS * SAMPLE_RATE)
    count = usable_end // window
    if count <= SILENCE_MIN_WINDOWS:
        return None

    trimmed = audio[: count * window].reshape(count, window)
    rms = np.sqrt(np.mean(trimmed**2, axis=1))
    silent = rms < SILENCE_RMS

    run = 0
    for index in range(count - 1, -1, -1):
        if silent[index]:
            run += 1
            if run >= SILENCE_MIN_WINDOWS:
                cut = index * window
                return cut if cut >= int(MIN_COMMIT_SECONDS * SAMPLE_RATE) else None
        else:
            run = 0
    return None


class DeepSeekTranscriber:
    SOURCE_NAME = "deepseek"

    def __init__(self, base_url: str = asr_cloud.DEFAULT_BASE_URL) -> None:
        self.base_url = base_url
        self._lock = threading.Lock()
        self._chunks: list[np.ndarray] = []
        self._committed = 0
        self._text = ""
        self._error = ""
        self._note = ""
        self._state = STATE_IDLE
        self._stream = None
        self._worker: threading.Thread | None = None
        self._stop_event = threading.Event()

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
        """不需要本地模型：有 DeepSeek Key 就绪。"""
        if not config.get_api_key():
            with self._lock:
                self._state = STATE_ERROR
                self._error = "还没有配置 DeepSeek API Key（语音识别需要）"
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
        if not config.get_api_key():
            message = "还没有配置 DeepSeek API Key（语音识别需要）"
            with self._lock:
                self._state = STATE_ERROR
                self._error = message
            return False, message

        try:
            import sounddevice as sd

            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                callback=self._audio_callback,
            )
            stream.start()
        except Exception as exc:  # noqa: BLE001
            message = (
                f"麦克风打不开：{exc}。"
                "请检查 Windows「设置 → 隐私和安全性 → 麦克风」是否允许桌面应用使用麦克风。"
            )
            with self._lock:
                self._state = STATE_ERROR
                self._error = message
            return False, message

        with self._lock:
            self._stream = stream
            self._chunks = []
            self._committed = 0
            self._text = ""
            self._error = ""
            self._note = ""
            self._state = STATE_RECORDING
            self._stop_event.clear()

        self._worker = threading.Thread(target=self._worker_loop, name="ds-asr-worker", daemon=True)
        self._worker.start()
        return True, ""

    def stop(self) -> str:
        with self._lock:
            if self._state != STATE_RECORDING:
                return self._text
            self._stop_event.set()

        worker = self._worker
        if worker is not None:
            worker.join(timeout=180)
        self._worker = None

        with self._lock:
            stream = self._stream
            self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:  # noqa: BLE001
                pass

        with self._lock:
            self._state = STATE_READY
            return self._text.strip()

    def last_recording(self) -> np.ndarray:
        with self._lock:
            chunks = list(self._chunks)
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(chunks)

    # ---------- 内部 ----------

    def _audio_callback(self, indata, frames, time_info, status) -> None:  # noqa: ANN001
        mono = indata[:, 0].copy()
        with self._lock:
            total = sum(chunk.size for chunk in self._chunks)
            if total < MAX_RECORDING_SECONDS * SAMPLE_RATE:
                self._chunks.append(mono)

    def _worker_loop(self) -> None:
        try:
            while not self._stop_event.is_set():
                time.sleep(TICK_SECONDS)
                self._commit(final=False)
            self._commit(final=True)
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._error = f"转写出错：{exc}"

    def _commit(self, final: bool) -> None:
        with self._lock:
            chunks = list(self._chunks)
            committed = self._committed
        if not chunks:
            return

        audio = np.concatenate(chunks)
        pending = audio[committed:]
        if pending.size == 0:
            return

        seconds = pending.size / SAMPLE_RATE
        if final:
            if seconds < 0.4:
                return
            piece = pending
        else:
            if seconds < MIN_COMMIT_SECONDS:
                return
            cut = find_silence_cut(pending)
            if cut is None:
                if seconds < FORCE_COMMIT_SECONDS:
                    return
                cut = int(FORCE_COMMIT_SECONDS * SAMPLE_RATE)
            piece = pending[:cut]

        try:
            text = asr_cloud.transcribe(piece, config.get_api_key(), self.base_url)
        except asr_cloud.ASREmptyError:
            # 这段全是静音/噪音，跳过（不算错误，免得界面上弹红字）
            with self._lock:
                self._committed = committed + piece.size
                self._error = ""
            return
        except asr_cloud.ASRError as exc:
            with self._lock:
                self._error = str(exc)
            logger.warning("DeepSeek 分段识别失败：%s", exc)
            return

        with self._lock:
            self._text = (self._text + text).strip()
            self._committed = committed + piece.size
            self._error = ""
