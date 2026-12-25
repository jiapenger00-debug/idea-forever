"""DeepSeek 语音识别（定稿）链路测试：本地起假 /v1/tools/asr 服务。

验证：假声卡喂 wav → 本地 Whisper 实时文本 → stop_recording 时上传 WAV 给云端 →
用云端返回的文字入库（asr_source == "deepseek"）→ 录音存档落盘。

用法：
    .venv\\Scripts\\python.exe tools\\e2e_deepseek_asr_mock_test.py
"""

from __future__ import annotations

import json
import sys
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from asr_smoke_test import load_wav  # noqa: E402

CLOUD_TEXT = "这是 DeepSeek 语音识别返回的定稿文本"
received: dict = {}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0") or 0)
        body = self.rfile.read(length)
        received["path"] = self.path
        received["bytes"] = len(body)
        received["has_file_field"] = b'name="file"' in body
        received["has_wav_header"] = b"RIFF" in body

        payload = {"request_id": "test-1", "text": CLOUD_TEXT, "duration_ms": 1234}
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class FakeInputStream:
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
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("假 DeepSeek ASR 服务：", f"http://127.0.0.1:{port}/v1/tools/asr")

    audio = load_wav(str(HERE.parent / "data" / "tts_test.wav"))
    fake = types.ModuleType("sounddevice")
    fake.InputStream = lambda **kwargs: FakeInputStream(audio, kwargs["callback"])
    sys.modules["sounddevice"] = fake

    from idea_forever import config
    from idea_forever.api import Api

    api = Api()
    cfg = config.Config.load()
    cfg.provider = "deepseek"
    cfg.base_url = f"http://127.0.0.1:{port}/v1"
    cfg.asr_engine = "auto"
    api._cfg = cfg
    config.get_api_key = lambda: "test-key"  # 进程内替换，不落盘

    deadline = time.time() + 180
    while time.time() < deadline and api.get_state().get("asr_state") not in ("ready", "error"):
        time.sleep(0.5)
    print("本地模型：", api.get_state().get("asr_state"))

    started = api.start_recording()
    print("开始录音：", started)
    if not started.get("ok"):
        return 2

    last = ""
    deadline = time.time() + 15
    while time.time() < deadline:
        text = api.get_state().get("text", "")
        if text != last:
            last = text
            print("本地实时预览：", text)
        if text and time.time() > deadline - 11:
            break
        time.sleep(0.3)

    result = api.stop_recording()
    print("停止：ok=", result.get("ok"), "| 来源=", result.get("asr_source"), "| error=", result.get("error"))
    print("假服务收到的请求：", received)
    idea = result.get("idea")
    if idea:
        print("入库内容：", idea["content"])

    ok = (
        result.get("ok")
        and result.get("asr_source") == "deepseek"
        and idea
        and idea["content"] == CLOUD_TEXT
        and received.get("path") == "/v1/tools/asr"
        and received.get("has_file_field")
        and received.get("has_wav_header")
    )
    server.shutdown()
    print("结论：", "通过" if ok else "不通过")
    return 0 if ok else 3


if __name__ == "__main__":
    raise SystemExit(main())
