"""实时语音转写：sounddevice 录音 + faster-whisper 增量重转写。

Whisper 不是流式模型，所以做法是「边录边把当前段整段重转写」：
界面上看到的是持续更新的实时文本，停止时把剩余部分定稿。
"""

from __future__ import annotations

import gc
import logging
import os
import threading
import time
from typing import Callable

import numpy as np

from . import config

SAMPLE_RATE = 16000
TICK_SECONDS = 1.0
MIN_NEW_SECONDS = 0.6
SEGMENT_MAX_SECONDS = 25.0
SEGMENT_FORCE_SECONDS = 50.0
SILENCE_RMS = 0.01
SILENCE_WINDOW_SECONDS = 0.1
SILENCE_MIN_WINDOWS = 4
SILENCE_TAIL_GUARD_SECONDS = 1.0
MAX_RECORDING_SECONDS = 120

# Whisper 对中文有时会输出繁体；给一句简体引导能把输出拉回简体。
SIMPLIFIED_PROMPT = "以下是普通话的句子，使用简体中文。"

STATE_IDLE = "idle"
STATE_LOADING = "loading"
STATE_READY = "ready"
STATE_RECORDING = "recording"
STATE_ERROR = "error"


# Whisper 偶尔会输出「小号」全角标点（﹐﹑﹔﹕﹒），统一成标准标点。
_PUNCTUATION_FIXES = str.maketrans(
    {"﹐": "，", "﹑": "、", "﹔": "；", "﹕": "：", "﹒": "。"}
)


def normalize_text(text: str) -> str:
    """把 Whisper 输出里的非标准标点换成标准全角标点。"""
    return text.translate(_PUNCTUATION_FIXES)


# 麦克风电平很低时，默认 VAD（阈值 0.5）会把整段当成静音滤掉 —— 先放大再降低阈值。
VAD_PARAMETERS = {
    "threshold": 0.35,
    "min_speech_duration_ms": 100,
    "min_silence_duration_ms": 300,
    "speech_pad_ms": 200,
}
QUIET_PEAK_TARGET = 0.5
QUIET_MAX_GAIN = 30.0


def boost_quiet(audio: np.ndarray) -> np.ndarray:
    """把过轻的录音放大到正常电平；本来就够响的原样返回。"""
    if audio.size == 0:
        return audio
    peak = float(np.max(np.abs(audio)))
    if peak < 1e-4:
        return audio
    gain = min(QUIET_PEAK_TARGET / peak, QUIET_MAX_GAIN)
    if gain <= 1.0:
        return audio
    return (audio * gain).astype(np.float32)


def resample_to_16k(audio: np.ndarray, source_rate: int) -> np.ndarray:
    """把任意采样率的录音线性插值成 16k（设备不接受 16k 时用）。"""
    if source_rate == SAMPLE_RATE or audio.size == 0:
        return audio
    target = max(1, int(round(audio.size * SAMPLE_RATE / source_rate)))
    positions = np.linspace(0, audio.size - 1, target)
    return np.interp(positions, np.arange(audio.size), audio).astype(np.float32)


def _find_silence_cut(audio: np.ndarray) -> int | None:
    """在音频里找最后一段足够长的静音，返回切点（采样点下标）。找不到返回 None。"""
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
                return cut if cut >= SAMPLE_RATE else None
        else:
            run = 0
    return None


class LiveTranscriber:
    SOURCE_NAME = "local"

    def __init__(self, model_name: str = "small", language: str = "zh") -> None:
        self.model_name = model_name
        self.language = language

        self._model = None
        self._input_rate = SAMPLE_RATE
        self._lock = threading.Lock()
        self._pending: list[np.ndarray] = []
        self._segment = np.zeros(0, dtype=np.float32)
        self._recording_chunks: list[np.ndarray] = []
        self._final_text = ""
        self._text = ""
        self._state = STATE_IDLE
        self._error = ""
        self._note = ""
        self._last_transcribed_size = 0
        self._stream = None
        self._worker: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._on_final: Callable[[str], None] | None = None

    def snapshot(self) -> dict:
        with self._lock:
            return {
            "state": self._state,
            "text": self._text,
            "error": self._error,
            "note": self._note,
        }

    def load_model(self, model_name: str | None = None) -> bool:
        if model_name:
            self.model_name = model_name
        with self._lock:
            self._state = STATE_LOADING
            self._error = ""
            self._note = ""
            self._model = None  # 先放掉旧模型，换模型时内存不翻倍

        gc.collect()

        # 国内拉模型走镜像、缓存落 D 盘；必须在 import faster_whisper 之前设好。
        os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
        os.environ.setdefault("HF_HOME", str(config.app_dir() / "hf"))
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:  # 打包版不包含本地 Whisper 依赖
            message = f"当前打包版不含本地 Whisper（{exc}），请用 DeepSeek 或通义引擎。"
            with self._lock:
                self._state = STATE_ERROR
                self._error = message
            return False

        # 内存紧张时大模型可能加载失败：先按用户选的试，失败再退到 base。
        requested = self.model_name
        last_error = ""
        logger = logging.getLogger("idea_forever.asr")
        logger.info("开始加载语音模型：%s", requested)
        for candidate in dict.fromkeys([requested, "base", "tiny"]):
            try:
                from faster_whisper import WhisperModel

                model = WhisperModel(
                    candidate,
                    device="cpu",
                    compute_type="int8",
                    download_root=str(config.models_dir()),
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("模型 %s 加载失败：%s", candidate, exc)
                last_error = str(exc)
                continue

            logger.info("语音模型就绪：%s", candidate)
            with self._lock:
                self._model = model
                self.model_name = candidate
                self._state = STATE_READY
                if candidate != requested:
                    self._note = (
                        f"{requested} 模型加载失败（{last_error}），已自动改用 {candidate}"
                    )
            return True

        with self._lock:
            self._state = STATE_ERROR
            self._error = f"语音模型加载失败：{last_error}"
        return False

    def start(self, on_final: Callable[[str], None] | None = None) -> tuple[bool, str]:
        with self._lock:
            if self._state == STATE_RECORDING:
                return False, "正在录音"
            if self._model is None:
                return False, "语音模型还没准备好（首次启动要下载模型，请稍等）"

        import sounddevice as sd

        stream = None
        input_rate = SAMPLE_RATE
        try:
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                callback=self._audio_callback,
            )
            stream.start()
        except Exception:  # noqa: BLE001
            # 有些输入设备（例如「立体声混音」）不接受 16k：退回设备默认采样率，稍后重采样。
            stream = None

        if stream is None:
            try:
                info = sd.query_devices(kind="input")
                input_rate = int(round(float(info.get("default_samplerate") or 48000)))
                stream = sd.InputStream(
                    samplerate=input_rate,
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
            self._input_rate = input_rate
            self._pending = []
            self._segment = np.zeros(0, dtype=np.float32)
            self._recording_chunks = []
            self._final_text = ""
            self._text = ""
            self._error = ""
            self._last_transcribed_size = 0
            self._state = STATE_RECORDING
            self._on_final = on_final
            self._stop_event.clear()

        self._worker = threading.Thread(target=self._worker_loop, name="asr-worker", daemon=True)
        self._worker.start()
        return True, ""

    def stop(self) -> str:
        with self._lock:
            if self._state != STATE_RECORDING:
                return self._text
            self._stop_event.set()

        worker = self._worker
        if worker is not None:
            worker.join(timeout=60)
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
            text = self._text
            callback = self._on_final
            self._on_final = None

        if callback is not None:
            try:
                callback(text)
            except Exception:  # noqa: BLE001
                pass
        return text

    def last_recording(self) -> np.ndarray:
        """最近一次录音的 16k 音频（给云端重新识别 / 存档用）。"""
        with self._lock:
            chunks = list(self._recording_chunks)
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(chunks)

    def _audio_callback(self, indata, frames, time_info, status) -> None:  # noqa: ANN001
        # PortAudio 线程：只做一件事，把音频块放进队列。丢帧（status 非空）不影响转写。
        with self._lock:
            self._pending.append(indata[:, 0].copy())

    def _worker_loop(self) -> None:
        try:
            while not self._stop_event.is_set():
                time.sleep(TICK_SECONDS)
                self._consume_pending()
                self._maybe_cut_segment()
                self._refresh_partial(force=False)
            self._consume_pending()
            self._refresh_partial(force=True)
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._state = STATE_ERROR
                self._error = f"转写出错：{exc}"

    def _consume_pending(self) -> None:
        with self._lock:
            chunks = self._pending
            self._pending = []
        if not chunks:
            return
        new_audio = resample_to_16k(np.concatenate(chunks), self._input_rate)
        with self._lock:
            # 整段录音单独留一份（给云端定稿 / 存档用），最多留 120 秒
            if sum(chunk.size for chunk in self._recording_chunks) < MAX_RECORDING_SECONDS * SAMPLE_RATE:
                self._recording_chunks.append(new_audio)
            if self._segment.size:
                self._segment = np.concatenate([self._segment, new_audio])
            else:
                self._segment = new_audio

    def _maybe_cut_segment(self) -> None:
        with self._lock:
            segment = self._segment
        if segment.size < int(SEGMENT_MAX_SECONDS * SAMPLE_RATE):
            return

        cut = _find_silence_cut(segment)
        if cut is None:
            if segment.size < int(SEGMENT_FORCE_SECONDS * SAMPLE_RATE):
                return
            cut = int(SEGMENT_MAX_SECONDS * SAMPLE_RATE)

        head_text = self._transcribe(segment[:cut])
        with self._lock:
            if head_text:
                self._final_text = (self._final_text + " " + head_text).strip()
            self._segment = segment[cut:]
            self._last_transcribed_size = 0

    def _refresh_partial(self, force: bool) -> None:
        with self._lock:
            segment = self._segment
            since = segment.size - self._last_transcribed_size
        if segment.size == 0:
            return
        if not force and since < int(MIN_NEW_SECONDS * SAMPLE_RATE):
            return

        partial = self._transcribe(segment)
        with self._lock:
            self._last_transcribed_size = segment.size
            final = self._final_text
            self._text = (final + " " + partial).strip() if final else partial

    def _transcribe(self, audio: np.ndarray) -> str:
        if audio.size < int(0.3 * SAMPLE_RATE):
            return ""
        model = self._model
        if model is None:
            return ""
        segments, _info = model.transcribe(
            boost_quiet(audio),
            language=self.language,
            beam_size=1,
            vad_filter=True,
            vad_parameters=VAD_PARAMETERS,
            condition_on_previous_text=False,
            temperature=0.0,
            initial_prompt=SIMPLIFIED_PROMPT,
        )
        return normalize_text("".join(segment.text for segment in segments).strip())
