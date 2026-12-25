"""端到端（API 层）测试：假声卡喂 wav → Api.start_recording → 实时文本 → stop_recording 落库。

真实麦克风在这台机器上收不到外放的声音（mic_diag 实测响度比 0.8），所以用假声卡
替换 sounddevice，其余链路（Api、LiveTranscriber、SQLite）全部用真实实现。

用法：
    .venv\\Scripts\\python.exe tools\\e2e_api_test.py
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


class FakeInputStream:
    """把整段 wav 按 0.2 秒一块、每 0.05 秒一块的速度推进录音回调。"""

    def __init__(self, audio, callback, samplerate=16000, chunk_seconds=0.2, **_kwargs):
        self.audio = audio
        self.callback = callback
        self.chunk = int(chunk_seconds * samplerate)
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        index = 0
        while index < self.audio.size and not self._stop.is_set():
            block = self.audio[index : index + self.chunk].reshape(-1, 1)
            self.callback(block, block.shape[0], None, None)
            index += self.chunk
            time.sleep(0.05)

    def stop(self):
        self._stop.set()

    def close(self):
        pass


def main() -> int:
    audio = load_wav(str(HERE.parent / "data" / "tts_test.wav"))

    fake = types.ModuleType("sounddevice")
    fake.InputStream = lambda **kwargs: FakeInputStream(audio, kwargs["callback"])
    sys.modules["sounddevice"] = fake

    from idea_forever.api import Api

    api = Api()
    deadline = time.time() + 180
    while time.time() < deadline and api.get_state().get("asr_state") not in ("ready", "error"):
        time.sleep(0.5)
    state = api.get_state()
    print("模型状态：", state.get("asr_state"), state.get("asr_error", ""))
    if state.get("asr_state") != "ready":
        return 2

    api.start_hotkey()
    print("热键：", api.hotkey_info())

    started = api.start_recording()
    print("开始录音：", started)
    if not started.get("ok"):
        return 3

    last = ""
    deadline = time.time() + 20
    while time.time() < deadline:
        text = api.get_state().get("text", "")
        if text != last:
            last = text
            print("实时：", text)
        if text and time.time() > deadline - 12:
            break
        time.sleep(0.3)

    result = api.stop_recording()
    print("停止：ok=", result.get("ok"), "| error=", result.get("error"))
    idea = result.get("idea")
    if idea:
        print(f"已入库 id={idea['id']} | 标题={idea['title']}")
        print("内容：", idea["content"])
    return 0 if result.get("ok") else 4


if __name__ == "__main__":
    raise SystemExit(main())
