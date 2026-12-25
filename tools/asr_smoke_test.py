"""语音识别冒烟测试：把一个 wav 转写成文字，验证模型能正常下载和推理。

用法：
    .venv\\Scripts\\python.exe tools\\asr_smoke_test.py <wav 文件> [语言，默认 zh]
"""

from __future__ import annotations

import os
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from idea_forever import config  # noqa: E402

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HOME", str(config.hf_home()))

from faster_whisper import WhisperModel  # noqa: E402


def load_wav(path: str) -> np.ndarray:
    """用标准库读 wav，转成 16k 单声道 float32。

    不走 faster-whisper 内部的 PyAV 解码：新版 PyAV 已经去掉它传的
    `metadata_errors` 参数，传文件路径会直接报错；传数组则完全不受影响。
    """
    with wave.open(path, "rb") as handle:
        channels = handle.getnchannels()
        rate = handle.getframerate()
        width = handle.getsampwidth()
        raw = handle.readframes(handle.getnframes())
    if width != 2:
        raise SystemExit(f"只支持 16 位 PCM wav，当前是 {width * 8} 位")

    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    if rate != 16000:
        target = int(len(data) * 16000 / rate)
        data = np.interp(
            np.linspace(0, len(data) - 1, target), np.arange(len(data)), data
        ).astype(np.float32)
    return data


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1

    wav = sys.argv[1]
    language = sys.argv[2] if len(sys.argv) > 2 else "zh"
    cfg = config.Config.load()

    print(f"模型目录：{config.models_dir()}")
    model = WhisperModel(
        cfg.whisper_model,
        device="cpu",
        compute_type="int8",
        download_root=str(config.models_dir()),
    )
    segments, info = model.transcribe(
        load_wav(wav),
        language=language,
        beam_size=1,
        vad_filter=True,
        condition_on_previous_text=False,
        temperature=0.0,
        initial_prompt="以下是普通话的句子，使用简体中文。",
    )
    text = "".join(segment.text for segment in segments).strip()
    print(f"音频：{wav}")
    print(f"语言：{info.language}（置信度 {info.language_probability:.2f}）")
    print(f"识别结果：{text}")
    return 0 if text else 2


if __name__ == "__main__":
    raise SystemExit(main())
