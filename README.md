<div align="center">

# idea forever

**按一下热键，说一句话，灵感就记下来了。**

语音实时出字 → DeepSeek 定稿 → AI 润色 → AI 充实 + 今天就能动手的落地方案

![platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6?logo=windows&logoColor=white)
![python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![ui](https://img.shields.io/badge/UI-pywebview%20%C2%B7%20WebView2-4F46E5)
![storage](https://img.shields.io/badge/storage-SQLite-003B57?logo=sqlite&logoColor=white)
![ai](https://img.shields.io/badge/AI-DeepSeek-4D6BFE)

<img src="docs/screenshots/app.png" width="880" alt="idea forever 主界面">

</div>

## ✨ 功能

- **🎙 热键说话，边说边出字** —— `Ctrl+Shift+Space` 开始 / 停止（被别的软件占用时自动退到 `Ctrl+Alt+Space` 等备选）；说话时按停顿分段上传 DeepSeek 语音识别，说几句就出几句准字
- **💾 说完即存** —— 自动存成一条灵感，本地 SQLite；可搜索、按状态筛选、置顶、导出 Markdown
- **🪄 AI 润色** —— 口语转写稿一键整理成书面文字（去口头禅、去重复、补标点、修同音错别字）；满意就「采用润色版」替换原文，不满意「丢弃」，原文不会被偷偷改掉
- **🧩 AI 充实 + 落地方案** —— 把一句话展开成「它到底是什么 / 为什么值得做 / 可能的做法 / 现在最大的不确定」，再给 3–6 条可勾选步骤（第一步是今天 30 分钟内能做完的事）+ 所需资源、主要风险、衡量标准
- **⌨️ 不想说话就直接打字**
- **🔒 数据只在本机** —— `data\ideas.db`；临时文件、WebView2 数据也都在 `data\` 下，不往 C 盘写

<img src="docs/screenshots/ai-plan.png" width="880" alt="AI 充实与落地方案">

## 🚀 快速开始

### 用 Release 里的 exe（推荐）

1. 到 [Releases](https://github.com/jiapenger00-debug/idea-forever/releases) 下载 `idea-forever-v1.0.0-win-x64.zip`，解压
2. 双击 `idea_forever.exe`（Windows 10/11；需要 WebView2 运行时，Win11 自带）
3. 点右上角「设置」→ 填 **DeepSeek API Key**（在 [platform.deepseek.com](https://platform.deepseek.com/) 创建）→ 保存
4. 按 `Ctrl+Shift+Space`（或点「开始说话」）说一句话，再按一次结束

- 数据目录在 exe 同级的 `data\`（首次启动自动创建）：`ideas.db` 灵感库、`config.json` 设置、`recordings\` 最近 10 次录音
- 换机器把整个文件夹拷走就行；API Key 存在 Windows 凭据管理器里，不在文件里

### 从源码运行

```powershell
cd idea_forever
$env:UV_PYTHON_INSTALL_DIR = "$PWD\.python"   # uv 把 Python 也装进项目目录
uv python install 3.12
uv venv --python .python\cpython-3.12-windows-x86_64-none\python.exe .venv
.venv\Scripts\activate
uv pip install -r requirements.txt
run.bat                                        # 或 .venv\Scripts\python app.py
```

- 用 Python 3.12（`ctranslate2` 在 3.13 上不一定有 wheel；默认引擎用不到它）
- 仓库自带 `uv.toml`（包缓存落 `.uv-cache`），所有东西都落在项目目录内，不写 C 盘
- 没装 uv 就用 conda：`conda create -n idea_forever python=3.12 -y && conda activate idea_forever && pip install -r requirements.txt`

## 🧭 使用流程

1. **按热键 / 点「开始说话」** → 说话，文字边走边出现在上方输入框
2. **再按一次** → 停止并保存，自动打开详情
3. 详情里可以改文字、加标签、换状态、置顶、导出、删除
4. 点 **「AI 润色」** → 口语稿变成书面稿 → 「采用润色版」或「丢弃」
5. 点 **「让 AI 充实」** → 生成说明和落地方案；步骤可直接勾选，进度会保存（列表上显示成 `2/5`）
6. 想补充要求（比如「预算 500 元以内」）填在输入框里再点「重新生成」

## ⚙️ 设置

| 字段 | 说明 |
| --- | --- |
| 服务商 | DeepSeek（默认）/ 通义千问（Qwen）/ 自定义 OpenAI 兼容接口 |
| 接口地址 | 填到 `/v1` 即可，代码补 `/chat/completions`；公网必须 HTTPS，明文 `http://` 只放行本机 / 局域网 |
| 模型名 | 默认 `deepseek-chat`（Qwen 为 `qwen-plus`） |
| API Key | 存 Windows 凭据管理器（`keyring`）；写入失败时退回 `data\api_key.txt` 并在界面说明 |
| 语音识别引擎 | `自动` / `强制 DeepSeek`（都是 DeepSeek 分段实时，需 DeepSeek Key）· `通义实时流式`（DashScope `paraformer-realtime-v2`，需单独的 DashScope Key）· `只用本地 Whisper`（要下模型，默认不用） |
| DashScope API Key | 通义实时识别用，可选 |

- DeepSeek 语音识别按音频时长计费（官方 0.78 元/小时，限时五折 0.39 元/小时）
- 热键默认值在 `idea_forever/config.py` 的 `DEFAULT_HOTKEY`，备选顺序在 `idea_forever/hotkey.py` 的 `FALLBACK_HOTKEYS`

## 📦 打包 exe

```powershell
.venv\Scripts\python.exe tools\build_exe.py --clean
```

产物 `dist\idea_forever\idea_forever.exe`（14.9 MB；整个文件夹约 106 MB，`_internal\` 是运行库）。

- **onedir 不是 onefile**：单文件版每次启动都要把 100 MB 运行库解压到临时目录（慢，而且默认落 C 盘 `%TEMP%`），所以用「文件夹 + exe」
- 打包版**不含本地 Whisper**（排除了 faster_whisper / ctranslate2 / av / tokenizers / onnxruntime），`local` 引擎会提示改用 DeepSeek / 通义
- `--clean` 只删 `exe` 和 `_internal`，不动 `data\`
- 构建时 `PYINSTALLER_CONFIG_DIR`、`TMP`/`TEMP` 都指到 D 盘（脚本里设好）
- 图标 `assets\idea_forever.ico`（16–256 多尺寸），exe 和窗口共用

## 📁 目录结构

```
app.py                    入口：窗口、热键、日志、临时目录
idea_forever/
  config.py               配置、路径、Key 存取（keyring）
  store.py                SQLite 存储（content / enriched / plan / polished / tags / status …）
  prompt.py               提示词、输出切分、方案清单解析与勾选
  ai.py                   OpenAI 兼容接口（充实 / 润色 / 测试连接）
  asr_deepseek.py         DeepSeek 分段实时转写（默认引擎）
  asr_cloud.py            DeepSeek 语音识别上传 / 分段 / 录音存档
  asr_qwen.py             通义实时流式（DashScope paraformer-realtime-v2）
  asr.py                  本地 Whisper（仅 local 引擎）
  hotkey.py               全局热键（Win32 RegisterHotKey）
  api.py                  给前端调的 JS 桥
  web/                    index.html / app.js / style.css（无 CDN、无构建步骤）
assets/idea_forever.ico   应用图标
tools/                    打包脚本 build_exe.py + 冒烟 / 端到端测试脚本
tests/                    纯逻辑与存储单测
docs/superpowers/         设计文档与实施计划
```

## 🧪 开发与测试

```powershell
.venv\Scripts\python.exe -m pytest -q                          # 21 个单测
.venv\Scripts\python.exe tools\e2e_polish_mock_test.py         # AI 润色（假 OpenAI）
.venv\Scripts\python.exe tools\e2e_deepseek_live_mock_test.py  # 分段实时（假 /v1/tools/asr + 假声卡）
.venv\Scripts\python.exe tools\e2e_enrich_mock_test.py         # AI 充实 + 清单勾选
.venv\Scripts\python.exe tools\e2e_qwen_mock_test.py           # 通义实时（假 dashscope）
```

端到端测试都跑在本地假服务上，不花钱；真实 Key 的验证记录见提交历史。

## ❓ 常见问题

- **麦克风打不开**：Windows「设置 → 隐私和安全性 → 麦克风」里允许桌面应用访问麦克风
- **热键没反应**：状态栏会显示当前实际生效的热键；若显示“被别的软件占用”，改 `FALLBACK_HOTKEYS`
- **识别不出文字**：确认设置里填了 DeepSeek API Key、引擎是 `自动` / `强制 DeepSeek`
- **中文口语太乱**：详情里点「AI 润色」
- **AI 报 401**：API Key 不对或没填；留空保存不会改动已保存的 Key

## ⚠️ 已知限制

- 只支持 Windows 10/11（WebView2 + Win32 全局热键）
- 语音识别依赖云端（DeepSeek / 通义）；离线的 `local` 引擎要另下模型，默认不用
- 单次录音最长 120 秒（DeepSeek 语音识别上限）
- AI 充实 / 润色的内容仅供参考，判断还是自己的
