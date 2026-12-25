"""麦克风自检：录 2 秒，打印样本数与音量，判断能不能录音。

用法：
    .venv\\Scripts\\python.exe tools\\mic_check.py [秒数]
"""

from __future__ import annotations

import sys
import time

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000


def main() -> int:
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 2.0
    chunks: list[np.ndarray] = []

    def callback(indata, frames, time_info, status) -> None:  # noqa: ANN001
        chunks.append(indata[:, 0].copy())

    print(f"默认输入设备：{sd.default.device[0]}")
    try:
        with sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=callback
        ):
            time.sleep(seconds)
    except Exception as exc:  # noqa: BLE001
        print(f"录音失败：{exc}")
        return 1

    if not chunks:
        print("没有收到音频数据")
        return 2

    audio = np.concatenate(chunks)
    rms = float(np.sqrt(np.mean(audio**2)))
    peak = float(np.max(np.abs(audio)))
    print(f"样本数 {audio.size}（{audio.size / SAMPLE_RATE:.2f} 秒）")
    print(f"平均音量 RMS {rms:.5f}，峰值 {peak:.4f}")
    print("结论：" + ("麦克风正常，有声音" if peak > 0.001 else "麦克风能录，但这段是静音"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
