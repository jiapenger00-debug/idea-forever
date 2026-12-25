"""真设备端到端：用系统「立体声混音」loopback 当输入，外放 wav，走 Api 全程。

和 e2e_api_test.py 的区别：这里不替换 sounddevice，用的是真实的音频设备，
验证的是「真实设备回调 → 增量转写 → Api.start_recording / stop_recording → 落库」。

用法：
    .venv\\Scripts\\python.exe tools\\e2e_loopback_test.py
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

LOOPBACK_HINT = "立体声混音"


def pick_loopback() -> tuple[int, str] | None:
    for index, device in enumerate(sd.query_devices()):
        if device["max_input_channels"] > 0 and LOOPBACK_HINT in device["name"]:
            return index, device["name"]
    return None


def play() -> subprocess.Popen:
    return subprocess.Popen(
        [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(HERE / "play_wav.ps1"), "data\\tts_test.wav",
        ]
    )


def main() -> int:
    picked = pick_loopback()
    if picked is None:
        print("没有找到「立体声混音」输入设备，跳过")
        return 2
    index, name = picked
    print(f"loopback 输入设备：{index} {name}")

    default_output = sd.default.device[1]
    sd.default.device = (index, default_output)
    print("当前默认输入：", sd.query_devices(kind="input")["name"])

    # 第一步：先测电平，确认 loopback 真的收到了外放的声音
    rate = int(round(float(sd.query_devices(index).get("default_samplerate") or 48000)))
    print("设备默认采样率：", rate)
    player = play()
    time.sleep(0.6)
    probe = sd.rec(int(3 * rate), samplerate=rate, channels=1, dtype="float32")
    sd.wait()
    player.wait(timeout=40)
    probe = probe.reshape(-1)
    rms = float(np.sqrt(np.mean(probe**2)))
    print(f"loopback 录音 RMS={rms:.4f} peak={float(np.max(np.abs(probe))):.4f}")
    if rms < 0.01:
        print("loopback 电平太低（可能是立体声混音被静音），放弃")
        return 3

    # 第二步：完整链路
    from idea_forever.api import Api

    api = Api()
    deadline = time.time() + 180
    while time.time() < deadline and api.get_state().get("asr_state") not in ("ready", "error"):
        time.sleep(0.5)
    state = api.get_state()
    print("模型状态：", state.get("asr_state"), state.get("asr_error", ""))
    if state.get("asr_state") != "ready":
        return 4

    started = api.start_recording()
    print("开始录音：", started)
    if not started.get("ok"):
        return 5

    player = play()
    last = ""
    deadline = time.time() + 30
    while time.time() < deadline and player.poll() is None:
        text = api.get_state().get("text", "")
        if text != last:
            last = text
            print("实时：", text)
        time.sleep(0.5)

    player.wait(timeout=40)
    time.sleep(1.2)

    result = api.stop_recording()
    print("停止：ok=", result.get("ok"), "| error=", result.get("error"))
    idea = result.get("idea")
    if idea:
        print(f"已入库 id={idea['id']} | 内容={idea['content']}")
    return 0 if result.get("ok") else 6


if __name__ == "__main__":
    raise SystemExit(main())
