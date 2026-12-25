"""麦克风诊断：看默认设备、录 2 秒静音的底噪，再在播放语音时录 6 秒看电平有没有变化。

用法：
    .venv\\Scripts\\python.exe tools\\mic_diag.py
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

HERE = Path(__file__).resolve().parent


def record(seconds: float) -> np.ndarray:
    frames = int(seconds * 16000)
    data = sd.rec(frames, samplerate=16000, channels=1, dtype="float32")
    sd.wait()
    return data.reshape(-1)


def describe(audio: np.ndarray) -> str:
    rms = float(np.sqrt(np.mean(audio**2))) if audio.size else 0.0
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    return f"rms={rms:.4f} peak={peak:.4f}"


def main() -> int:
    print("默认输入：", sd.query_devices(kind="input")["name"])
    print("默认输出：", sd.query_devices(kind="output")["name"])

    quiet = record(2.0)
    print("静音 2 秒：", describe(quiet))

    player = subprocess.Popen(
        [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(HERE / "play_wav.ps1"), "data\\tts_test.wav",
        ]
    )
    time.sleep(0.3)
    loud = record(6.0)
    print("播放时 6 秒：", describe(loud))
    player.wait(timeout=30)

    quiet_rms = float(np.sqrt(np.mean(quiet**2)))
    loud_rms = float(np.sqrt(np.mean(loud**2)))
    ratio = loud_rms / quiet_rms if quiet_rms > 1e-9 else float("inf")
    print(f"响度比：{ratio:.1f} 倍")
    if ratio < 2.0:
        print("结论：播放的声音几乎没进麦克风（可能是耳机输出、音量过低或麦克风被静音）")
    else:
        print("结论：麦克风能收到播放的声音")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
