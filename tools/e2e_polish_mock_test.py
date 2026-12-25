"""AI 润色链路测试：本地假 OpenAI 服务。

验证：polish_idea → 状态 done → idea.polished 有值 → apply_polished 后 content 变成润色版、polished 清空。

用法：
    .venv\\Scripts\\python.exe tools\\e2e_polish_mock_test.py
"""

from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

POLISHED = "我今天想做一个语音记录工具，能随时把想法说出来并记录下来。"
RAW = "嗯 那个 我今天想做一个语音记录的东西 呃 就是能说话的"


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        system = ""
        if body.get("messages"):
            system = body["messages"][0].get("content", "")
        # 确认发给模型的是润色提示词
        assert "润色" in system or "速记编辑" in system, system[:60]
        payload = {"choices": [{"message": {"role": "assistant", "content": POLISHED}}]}
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("假 OpenAI 服务：", f"http://127.0.0.1:{port}/v1")

    import os

    os.environ["IDEA_FOREVER_DATA_DIR"] = str(HERE.parent / "data" / "tmp" / "polish_e2e")

    from idea_forever import config, store
    from idea_forever.api import Api

    api = Api()
    cfg = config.Config.load()
    cfg.base_url = f"http://127.0.0.1:{port}/v1"
    cfg.provider = "custom"
    cfg.asr_engine = "deepseek"
    api._cfg = cfg
    config.get_api_key = lambda: "test-key"

    idea = store.add_idea(RAW)
    idea_id = idea["id"]
    print("原始：", RAW)

    started = api.polish_idea(idea_id)
    print("polish_idea：", started)
    if not started.get("ok"):
        return 2

    status = {"state": "running"}
    deadline = time.time() + 30
    while time.time() < deadline:
        status = api.get_polish_status(idea_id)
        if status["state"] != "running":
            break
        time.sleep(0.2)
    print("任务状态：", status)
    if status["state"] != "done":
        return 3

    idea = api.get_idea(idea_id)
    print("polished：", idea["polished"])
    if idea["polished"] != POLISHED:
        return 4

    applied = api.apply_polished(idea_id)
    print("apply_polished：ok=", applied.get("ok"), "| content=", applied["idea"]["content"])
    ok = applied["ok"] and applied["idea"]["content"] == POLISHED and applied["idea"]["polished"] == ""
    print("结论：", "通过" if ok else "不通过")
    server.shutdown()
    return 0 if ok else 5


if __name__ == "__main__":
    raise SystemExit(main())
