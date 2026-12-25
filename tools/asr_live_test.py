"""实时转写集成测试：用假麦克风把 wav 分块喂进 LiveTranscriber。

验证的是「录音回调 → 队列 → 每秒重转写 → 停止定稿」这条链路，不碰真实麦克风。

用法：
    .venv\\Scripts\\python.exe tools\\asr_live_test.py data\\tts_test.wav
"""

from __future__ import annotations

import sys
import threading
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from asr_smoke_test import load_wav  # noqa: E402
from idea_forever import asr, config  # noqa: E402


class FakeInputStream:
    """按 0.2 秒一块、每 0.05 秒一块的速度把音频推进回调，模拟实时说话。"""

    def __init__(self, audio, callback, samplerate=16000, chunk_seconds=0.2, **_kwargs):
        self.audio = audio
        self.callback = callback
        self.chunk = int(chunk_seconds * samplerate)
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._pump, daemon=True)
        self._thread.start()

    def _pump(self):
        index = 0
        total = self.audio.size
        while index < total and not self._stop.is_set():
            block = self.audio[index : index + self.chunk].reshape(-1, 1)
            self.callback(block, block.shape[0], None, None)
            index += self.chunk
            time.sleep(0.05)

    def stop(self):
        self._stop.set()

    def close(self):
        pass


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1

    audio = load_wav(sys.argv[1])
    print(f"音频长度：{audio.size / 16000:.1f} 秒")

    fake = types.ModuleType("sounddevice")
    fake.InputStream = lambda **kwargs: FakeInputStream(audio, kwargs["callback"])
    sys.modules["sounddevice"] = fake

    cfg = config.Config.load()
    transcriber = asr.LiveTranscriber(model_name=cfg.whisper_model, language=cfg.language)
    print("加载模型…")
    if not transcriber.load_model():
        print("模型加载失败：", transcriber.snapshot()["error"])
        return 2

    ok, message = transcriber.start()
    if not ok:
        print("开始录音失败：", message)
        return 3

    last = ""
    deadline = time.time() + 12
    while time.time() < deadline:
        snapshot = transcriber.snapshot()
        if snapshot["text"] != last:
            last = snapshot["text"]
            print(f"实时文本：{last}")
        if last and time.time() > deadline - 6:
            break
        time.sleep(0.3)

    final = transcriber.stop()
    print(f"停止后定稿：{final}")
    print("状态：", transcriber.snapshot()["state"], "| 备注：", transcriber.snapshot()["note"] or "无")
    return 0 if final.strip() else 4


if __name__ == "__main__":
    raise SystemExit(main())
