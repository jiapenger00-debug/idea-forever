# idea forever 实施计划

> 配套设计文档：`docs/superpowers/specs/2026-12-25-idea-forever-design.md`

**目标**：Windows 桌面 App，按热键说话、实时出字、落库，可选 AI 充实 + 落地方案。

**架构**：pywebview 窗口 + Python 业务；SQLite 存储；本地 faster-whisper 增量转写；AI 走 OpenAI 兼容接口。

**技术栈**：Python 3.12（独立虚拟环境）、pywebview、faster-whisper、sounddevice、numpy、requests、keyring、pytest。

**前提**：开发机不能擅自装依赖或启动窗口，所以"能跑起来"这一步要由你在本机执行；我能保证的是代码完整、纯逻辑有单测覆盖、语法与结构自检通过。

---

## 阶段 0：环境与骨架

**文件**
- 新建：`requirements.txt`、`.gitignore`、`run.bat`
- 新建：`docs/superpowers/specs/…`、`docs/superpowers/plans/…`

**验证（你本机）**
```
uv venv --python 3.12 .venv
.venv\Scripts\activate
uv pip install -r requirements.txt
```
预期：安装成功。若 `ctranslate2` 报没有 wheel，说明用的不是 3.12。

---

## 阶段 1：纯逻辑 + 存储（可单测）

**文件**
- 新建：`idea_forever/__init__.py`
- 新建：`idea_forever/config.py`
- 新建：`idea_forever/prompt.py`
- 新建：`idea_forever/store.py`
- 新建：`tests/test_prompt.py`、`tests/test_store.py`

**验证**
```
pytest -q
```
预期：全部通过。

---

## 阶段 2：AI 与语音

**文件**
- 新建：`idea_forever/ai.py`
- 新建：`idea_forever/asr.py`
- 新建：`idea_forever/hotkey.py`

**要点**
- `asr.py` 先设 `HF_ENDPOINT` 再 import `faster_whisper`（国内拉模型走镜像）；模型放 `data\models`（D 盘）。
- 录音 16kHz 单声道 float32；每 1 秒把当前段整段重转写；段长超 25 秒在静音处切段定稿。
- 热键用 ctypes 调 `RegisterHotKey`，注册失败要能报出状态。

**验证（你本机）**：启动 App 后状态栏显示"模型已就绪"（首次会下载约 500MB）。

---

## 阶段 3：界面与桥接

**文件**
- 新建：`idea_forever/api.py`（JS 桥）
- 新建：`idea_forever/web/index.html`、`app.js`、`style.css`
- 新建：`app.py`

**要点**
- 前端轮询 `get_state()` 取实时文本与转写状态；AI 充实用后台线程 + 轮询任务状态，不阻塞界面。
- 停止录音后自动落库；未识别出文字时不建空记录。

**验证（你本机）**：按 `Ctrl+Shift+Space` 说话 → 文字实时出现 → 再按一次 → 列表新增一条；点"AI 充实"→ 详情出现说明与可勾选方案。

---

## 阶段 4：文档

**文件**
- 新建：`README.md`（安装、启动、首次下模型、设置、常见问题）

**验收**：照 README 从零跑通一次。
