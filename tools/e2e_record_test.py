"""端到端录音测试：真实麦克风 + 外放一段语音 → 实时文本 → 停止落库。

验证的是「真麦克风 → sounddevice → 增量转写 → Api.stop_recording → SQLite」整条链路。

用法：
    .venv\\Scripts\\python.exe tools\\e2e_record_test.py [相对项目根的 wav 路径]
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from idea_forever.api import Api  # noqa: E402


def wait_model(api: Api, timeout: float = 180) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        state = api.get_state()
        if state["asr_state"] in ("ready", "error"):
            return state
        time.sleep(0.5)
    return api.get_state()


def main() -> int:
    # play_wav.ps1 接收的是相对项目根的路径
    wav = sys.argv[1] if len(sys.argv) > 1 else "data\\tts_test.wav"

    api = Api()
    state = wait_model(api)
    print("模型状态：", state["asr_state"], state.get("asr_error", ""))

    hotkey = api.hotkey_info()
    print("热键：", hotkey)
    if state["asr_state"] != "ready":
        return 2

    started = api.start_recording()
    print("开始录音：", started)
    if not started.get("ok"):
        return 3

    # 用扬声器把语音放出来，让麦克风真的收到声音。
    player = subprocess.Popen(
        [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(HERE / "play_wav.ps1"), wav,
        ]
    )

    last = ""
    deadline = time.time() + 30
    while time.time() < deadline and player.poll() is None:
        text = api.get_state()["text"]
        if text != last:
            last = text
            print("实时：", text)
        time.sleep(0.5)

    player.wait(timeout=30)
    time.sleep(1.2)

    result = api.stop_recording()
    print("停止：ok=", result.get("ok"), "| error=", result.get("error"))
    idea = result.get("idea")
    if idea:
        print(f"已入库 id={idea['id']} | 标题={idea['title']} | 内容={idea['content']}")
    return 0 if result.get("ok") else 4


if __name__ == "__main__":
    raise SystemExit(main())
