"""云端语音识别（DeepSeek ASR）：整段录音上传，拿回高质量转写。

接口：POST {base_url}/tools/asr，multipart/form-data 的 file 字段，
支持 16 位 PCM WAV / Ogg Opus，最长 120 秒、最大 8 MiB，非流式。
文档：https://api-docs.deepseek.com/zh-cn/guides/asr
"""

from __future__ import annotations

import io
import time
import wave
from pathlib import Path

import numpy as np
import requests

from . import config

SAMPLE_RATE = 16000
MAX_SECONDS = 120
MAX_BYTES = 8 * 1024 * 1024
DEFAULT_BASE_URL = "https://api.deepseek.com/v1"


class ASRError(Exception):
    """给用户看的中文错误。"""


def encode_wav(audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> bytes:
    """float32 [-1,1] → 16 位 PCM 单声道 WAV 字节。"""
    clipped = np.clip(audio, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype(np.int16).tobytes()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm)
    return buffer.getvalue()


def _post(wav: bytes, url: str, api_key: str, timeout: int = 120) -> str:
    try:
        response = requests.post(
            url,
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": ("audio.wav", wav, "audio/wav")},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise ASRError(f"网络请求失败：{exc}") from exc

    if response.status_code >= 300:
        detail = response.text.strip()[:200] or f"HTTP {response.status_code}"
        raise ASRError(f"DeepSeek 语音识别失败（HTTP {response.status_code}）：{detail}")

    try:
        data = response.json()
    except ValueError as exc:
        raise ASRError("DeepSeek 语音识别返回的不是 JSON") from exc

    text = str(data.get("text") or "").strip()
    if not text:
        raise ASREmptyError("DeepSeek 语音识别没有返回文字")
    return text


def transcribe(audio: np.ndarray, api_key: str, base_url: str = DEFAULT_BASE_URL) -> str:
    """把 16k 单声道 float32 音频交给 DeepSeek ASR，返回文字。超过 120 秒自动分段。"""
    api_key = (api_key or "").strip()
    if not api_key:
        raise ASRError("还没有配置 DeepSeek API Key")
    if audio.size == 0:
        raise ASRError("没有音频")

    url = (base_url or DEFAULT_BASE_URL).rstrip("/") + "/tools/asr"
    chunk_size = MAX_SECONDS * SAMPLE_RATE
    pieces: list[str] = []
    for start in range(0, audio.size, chunk_size):
        wav = encode_wav(audio[start : start + chunk_size])
        if len(wav) > MAX_BYTES:
            raise ASRError("音频太大（超过 8 MiB）")
        pieces.append(_post(wav, url, api_key))
    return "".join(pieces)


def save_recording(audio: np.ndarray, keep: int = 10) -> Path | None:
    """把这次录音存到 data/recordings/ 下（只留最近 keep 条），方便回听排查。"""
    if audio.size == 0:
        return None
    directory = config.app_dir() / "recordings"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / time.strftime("rec-%Y%m%d-%H%M%S.wav")
    path.write_bytes(encode_wav(audio))
    files = sorted(directory.glob("rec-*.wav"))
    for old in files[:-keep]:
        old.unlink(missing_ok=True)
    return path
