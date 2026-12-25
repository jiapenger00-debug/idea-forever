"""DeepSeek 分段实时识别测试：本地假 /v1/tools/asr + 假声卡。

验证：录音时按停顿切段上传、文本逐段累加、stop 时把尾段补上。
每次上传都返回「第N段。」，所以最终文本 = 「第1段。第2段。…」。

用法：
    .venv\\Scripts\\python.exe tools\\e2e_deepseek_live_mock_test.py
"""

from __future__ import annotations

import json
import sys
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

uploads: list[int] = []


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0") or 0)
        self.rfile.read(length)
        uploads.append(length)
        n = len(uploads)
        payload = {"request_id": f"r{n}", "text": f"第{n}段。", "duration_ms": 1000}
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def build_audio() -> np.ndarray:
    """1.5 秒「说话」+ 0.6 秒停顿 + 1.5 秒「说话」。"""
    t = np.linspace(0, 1.5, int(16000 * 1.5), dtype=np.float32)
    tone = (0.25 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    silence = np.zeros(int(16000 * 0.6), dtype=np.float32)
    return np.concatenate([tone, silence, tone])


class FakeInputStream:
    def __init__(self, audio, callback, samplerate=16000, chunk_seconds=0.1, **_kwargs):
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
            time.sleep(0.02)

    def stop(self):
        self._stop.set()

    def close(self):
        pass


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("假 DeepSeek ASR：", f"http://127.0.0.1:{port}/v1/tools/asr")

    audio = build_audio()
    sd = types.ModuleType("sounddevice")
    sd.InputStream = lambda **kwargs: FakeInputStream(audio, kwargs["callback"])
    sys.modules["sounddevice"] = sd

    from idea_forever import config
    from idea_forever.asr_deepseek import DeepSeekTranscriber

    config.get_api_key = lambda: "test-key"  # 进程内替换

    transcriber = DeepSeekTranscriber(base_url=f"http://127.0.0.1:{port}/v1")
    if not transcriber.load_model():
        print("load_model 失败：", transcriber.snapshot())
        return 2
    print("状态：", transcriber.snapshot()["state"])

    ok, message = transcriber.start()
    print("开始：", ok, message)
    if not ok:
        return 3

    seen = []
    deadline = time.time() + 8
    while time.time() < deadline:
        text = transcriber.snapshot()["text"]
        if text and (not seen or seen[-1] != text):
            seen.append(text)
            print("实时：", text)
        time.sleep(0.3)

    final = transcriber.stop()
    print("定稿：", final)
    print("上传次数：", len(uploads), "字节：", uploads)
    print("存档音频样本数：", transcriber.last_recording().size)

    ok = bool(final) and len(uploads) >= 2 and "第1段。" in final
    print("结论：", "通过" if ok else "不通过")
    server.shutdown()
    return 0 if ok else 4


if __name__ == "__main__":
    raise SystemExit(main())
