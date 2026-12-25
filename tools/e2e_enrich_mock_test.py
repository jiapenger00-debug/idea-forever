"""AI 充实链路测试：本地起一个假 OpenAI 兼容服务，验证 enrich_idea → 写库 → 清单解析 → 勾选。

不碰真实 API Key（进程内替换 config.get_api_key），也不改用户设置文件。

用法：
    .venv\\Scripts\\python.exe tools\\e2e_enrich_mock_test.py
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

REPLY = """## 灵感充实
这条灵感说的是用语音把想到的点子记下来。

### 为什么值得做
说话比打字快，灵感不等人。

### 最大的不确定
识别准确率。

## 落地方案
- [ ] 今天先记三条：打开 App 说三句话
- [ ] 明天回看：看看哪条值得做
**所需资源**：电脑、麦克风
**主要风险**：安静环境识别更准
**衡量标准**：一周内积累 10 条
"""


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        if not body.get("messages"):
            self.send_response(400)
            self.end_headers()
            return

        payload = {
            "choices": [
                {"message": {"role": "assistant", "content": REPLY}, "finish_reason": "stop"}
            ]
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):  # 静音
        pass


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("假 AI 服务：", f"http://127.0.0.1:{port}/v1")

    from idea_forever import config, prompt
    from idea_forever.api import Api

    cfg = config.Config(
        provider="custom",
        base_url=f"http://127.0.0.1:{port}/v1",
        model="mock-model",
        whisper_model=config.Config.load().whisper_model,
    )

    api = Api()
    api._cfg = cfg
    config.get_api_key = lambda: "test-key"  # 进程内替换，不写盘、不改 keyring

    idea_id = 1
    started = api.enrich_idea(idea_id, "预算 0 元")
    print("enrich_idea:", started)
    if not started.get("ok"):
        return 2

    status = {"state": "running", "message": ""}
    deadline = time.time() + 30
    while time.time() < deadline:
        status = api.get_ai_status(idea_id)
        if status["state"] != "running":
            break
        time.sleep(0.2)
    print("ai 任务状态：", status)
    if status["state"] != "done":
        return 3

    idea = api.get_idea(idea_id)
    print("状态：", idea["status"], "| 清单条数：", len(idea["checklist"]), "| 进度：", idea["progress"])
    print("enriched 摘要：", idea["enriched"].replace("\n", " ")[:60])
    print("plan 首行：", idea["plan"].splitlines()[0])
    if not idea["checklist"] or idea["progress"]["total"] != 2:
        return 4

    line_index = idea["checklist"][0]["line_index"]
    toggled = api.toggle_step(idea_id, line_index, True)
    print("勾选第一条：", toggled["ok"], toggled["idea"]["progress"])
    if toggled["idea"]["progress"]["done"] != 1:
        return 5

    # 重新从库里读一遍，确认勾选真的落盘了（不是只看返回值）
    reloaded = api.get_idea(idea_id)
    done_count, total = prompt.checklist_progress(reloaded["plan"])
    print(f"重新读库后的进度：{done_count}/{total} | 状态：{reloaded['status']}")
    if done_count != 1:
        return 6
    server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
