# idea forever

Windows 桌面 App：**按一下热键，说一句话，灵感就记下来了。**

- 实时语音记录：全局热键开始 / 停止（默认 `Ctrl+Shift+Space`，被占用时自动退到 `Ctrl+Alt+Space` 等备选），文字边说边出现在屏幕上，停止即存成一条灵感
- DeepSeek 语音识别（默认引擎）：边说边按停顿分段上传 `/v1/tools/asr`，说几句就出几句准字（0.78 元/小时，限时五折 0.39 元/小时；**不再需要本地 Whisper 模型**）
- 可选实时流式：通义（DashScope）`paraformer-realtime-v2`，边说边出准确文字（需 DashScope Key，设置里切到 `qwen`）
- 也可以直接打字保存
- **AI 润色**：口语转写稿一键整理成书面文字（去口头禅 / 重复、补标点、修同音错别字），可「采用」替换原文或「丢弃」
- AI 充实 + 落地方案（可勾选步骤），沿用 ideal idea 那套提示词
- 搜索、状态筛选、置顶、导出 Markdown
- 数据只存本机：项目目录下的 `data\ideas.db`（D 盘），可用环境变量 `IDEA_FOREVER_DATA_DIR` 改

技术栈：Python 3.12 + pywebview（Edge WebView2）+ SQLite + DeepSeek 语音识别 + OpenAI 兼容接口（DeepSeek / 通义千问）。`faster-whisper` 只在 `local` 引擎时用得到（默认不装模型）。

## 安装

faster-whisper 的底层依赖 `ctranslate2` 在 Python 3.13 上可能没有 wheel，所以用 **Python 3.12 的独立虚拟环境**，不要装进现有 conda base。

```powershell
cd D:\Coding\vibe_coding项目\idea_forever
$env:UV_PYTHON_INSTALL_DIR = "D:\Coding\vibe_coding项目\idea_forever\.python"  # uv 把 Python 也装到 D 盘
uv python install 3.12
uv venv --python .python\cpython-3.12-windows-x86_64-none\python.exe .venv
.venv\Scripts\activate
uv pip install -r requirements.txt
```

本项目自带 `uv.toml`（包缓存落 `.uv-cache`），Python 用上面的 `UV_PYTHON_INSTALL_DIR` 装进 `.python`，数据落 `data/`，全在 D 盘项目目录内，不写 C 盘。

没有 uv 就用 conda：

```powershell
conda create -n idea_forever python=3.12 -y
conda activate idea_forever
pip install -r requirements.txt
```

如果安装时报 `no matching distribution found for ctranslate2`，说明当前不是 3.12。

## 启动

```powershell
run.bat
```

或 `.venv\Scripts\python app.py`。

默认 `deepseek` 引擎**不需要下载任何模型**（前提是设置里填了 DeepSeek API Key），状态栏显示"就绪 · 按 <热键> 开始 / 停止"之后就能录音。只有把引擎切到 `local` 才会去下 Whisper 模型（`small` 约 500MB，走 `hf-mirror.com` 镜像，放 `data\models`）。

## 打包成 exe

```powershell
.venv\Scripts\python.exe tools\build_exe.py --clean
```

产物：`dist\idea_forever\idea_forever.exe`（14.9 MB；整个文件夹约 106 MB，`_internal\` 是运行库）。

- 双击 exe 就能用，目标机器**不需要装 Python**；数据目录在 exe 同级的 `data\`（首次启动自动创建）。
  想带上现有记录：把 `data\ideas.db`、`data\config.json` 拷到 `dist\idea_forever\data\` 即可（API Key 在 Windows 凭据管理器里，两个版本共用）。
- **onedir 不是 onefile**：单文件版每次启动都要把 100 MB 运行库解压到临时目录（慢，而且默认落 C 盘 `%TEMP%`），所以用「文件夹 + exe」。
- 打包版**不含本地 Whisper**（排除了 faster_whisper / ctranslate2 / av / tokenizers / onnxruntime / huggingface_hub），`local` 引擎在打包版里会提示改用 DeepSeek / 通义。
- 打包时把 `PYINSTALLER_CONFIG_DIR` 和 `TMP`/`TEMP` 指到 D 盘（脚本里已设好），PyInstaller 的缓存不会写 C 盘。
- 图标 `assets\idea_forever.ico`（由 iOS 版 1024 图标转的 16–256 多尺寸 ico），exe 和窗口都用它。

## 用法

1. 按热键（默认 `Ctrl+Shift+Space`；被别的软件占用时自动换下一个，本机现在是 `Ctrl+Alt+Space`），或点「开始说话」，对着麦克风说。
2. 文字实时出现在上方文本框；说完再按一次热键，自动存成一条灵感并打开详情。
3. 详情里可以改文字、加标签、换状态、置顶、导出、删除。
4. 点「AI 润色」把口语稿整成书面文字 → 满意就点「采用润色版」替换原文，或「丢弃」；原文不会被直接改掉。
5. 点「让 AI 充实」→ 生成说明和落地方案；方案步骤可以直接勾选，勾选状态会保存。

## 设置

右上角「设置」：

| 字段 | DeepSeek | 通义千问 |
| --- | --- | --- |
| 服务商 | DeepSeek | 通义千问（Qwen） |
| 接口地址 | `https://api.deepseek.com/v1` | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| 模型 | `deepseek-chat` | `qwen-plus` |
| API Key | platform.deepseek.com 创建 | 阿里云百炼控制台创建 |

- Base URL 填到 `/v1` 即可，代码会补 `/chat/completions`；公网地址必须 HTTPS，明文 `http://` 只放行本机 / 局域网。
- API Key 存 Windows 凭据管理器（`keyring`）；写入失败时退回 `data\api_key.txt` 并在界面上说明。
- 语音识别引擎：`自动` / `强制 DeepSeek`（都是 DeepSeek 分段实时，需 DeepSeek Key）/ `通义实时流式`（DashScope paraformer-realtime-v2，需单独的 DashScope API Key 字段）/ `只用本地 Whisper`（要下模型，默认不用）。
- 本地语音模型只有 `local` 引擎才用得到（base / small / medium）。
- 每次录音会存一份 wav 到 `data\recordings\`（只留最近 10 条），方便回听排查；用 DeepSeek 定稿时会把这份音频上传给 DeepSeek。
- 热键默认值在 `idea_forever/config.py` 的 `DEFAULT_HOTKEY`，备选顺序在 `idea_forever/hotkey.py` 的 `FALLBACK_HOTKEYS`。

## 常见问题

- **麦克风打不开**：Windows「设置 → 隐私和安全性 → 麦克风」里允许桌面应用访问麦克风。
- **热键没反应**：状态栏会显示当前实际生效的热键；若显示"被别的软件占用"，说明连备选也全被占了，改 `FALLBACK_HOTKEYS`。
- **识别不出文字**：先跑 `tools\mic_diag.py` 看麦克风电平（低于 0.01 基本收不到声音）。转写前已做增益归一 + VAD 阈值降到 0.35，但麦克风本身没声音的话还是不会有字。
- **模型下载卡住**：只有 `local` 引擎才要下模型；切回 `deepseek` 就不用。要下就确认能访问 `hf-mirror.com`，或手动放到 `data\models`。
- **AI 报 401**：API Key 不对或没填。留空保存不会改动已保存的 Key，要清掉点「清除 Key」。
- **中文口语太乱**：详情里点「AI 润色」。
- **识别不准**：确认设置里填了 DeepSeek API Key 且引擎是 `自动` / `强制 DeepSeek`（这时实时文字就是 DeepSeek 出的）；想更实时可以填 DashScope Key 切 `通义实时流式`。

## 目录结构

```
app.py                    入口：创建窗口、启动全局热键
idea_forever/
  config.py               配置、路径、API Key 存取
  store.py                SQLite 存储
  prompt.py               提示词、输出切分、方案清单解析与勾选
  ai.py                   调用 OpenAI 兼容接口
  asr.py                  录音 + 增量转写（本地 Whisper，仅 local 引擎）
  asr_cloud.py            DeepSeek 语音识别（上传 / 分段 / 存档）
  asr_deepseek.py         DeepSeek 分段实时转写（默认引擎）
  asr_qwen.py             通义实时流式识别（DashScope paraformer-realtime-v2）
  hotkey.py               全局热键（Win32 RegisterHotKey）
  api.py                  给前端调的 JS 桥
  web/                    index.html / app.js / style.css
tests/                    纯逻辑与存储单测
tools/                    冒烟 / 端到端测试与诊断脚本（asr_live_test、e2e_api_test、mic_diag…）、build_exe.py 打包脚本
assets/idea_forever.ico   应用图标（exe + 窗口）
dist/idea_forever/        exe 产物（git 忽略）
docs/superpowers/         设计文档与实施计划
```

## 当前状态（已实跑验证）

在本机（Windows 11 + Python 3.12.15 虚拟环境）实际跑过的结果：

| 项 | 结果 |
| --- | --- |
| 单元测试 `pytest -q` | 21 通过 |
| 本地模型 | 已按要求清除（`data\models` 605MB 删除，`data\hf` 缓存也清了） |
| 实时转写（`tools\asr_live_test.py`，假声卡按实时速度喂 wav） | 实时文本分两段更新，停止后定稿 |
| API 端到端（`tools\e2e_api_test.py`，假声卡 + 真实 Api + SQLite） | 录音 → 实时文本 → 入库（id=1） |
| 真实窗口（pythonw 启动 + 截图） | 界面渲染正常，状态栏「就绪 · 按 Ctrl+Alt+Space 开始 / 停止」，列表显示已入库记录 |
| 全局热键 | `Ctrl+Shift+Space` 被占用 → 自动退到 `Ctrl+Alt+Space`，注册成功 |
| 真设备端到端（`tools\e2e_loopback_test.py`，系统「立体声混音」loopback 当输入，48000 Hz → 重采样 16k） | 实时文本两段更新，停止入库 id=2 |
| AI 充实链路（`tools\e2e_enrich_mock_test.py`，本地假 OpenAI 服务） | enrich_idea → 状态 planned，清单 2 条，勾选后 1/2，重新读库确认落盘 |
| DeepSeek 定稿链路（`tools\e2e_deepseek_asr_mock_test.py`，本地假 `/v1/tools/asr`） | 上传 203KB WAV（multipart `file`）→ 用云端文字入库，`asr_source=deepseek`，录音存档落盘 |
| 通义实时流式链路（`tools\e2e_qwen_mock_test.py`，假 dashscope + 假声卡） | `paraformer-realtime-v2` / pcm / 16000 / `language_hints=[zh]`，发 9 帧（100ms/帧），半句→整句累积，`stop` 定稿一致 |
| DeepSeek 分段实时（`tools\e2e_deepseek_live_mock_test.py`，假 `/v1/tools/asr` + 假声卡） | 录音中按停顿提交 1 段（48KB）+ 停止补尾段（64KB），文本「第1段。」→「第1段。第2段。」，上传 2 次 |
| AI 润色链路（`tools\e2e_polish_mock_test.py`，假 OpenAI） | polish_idea → done → polished 落库 → apply_polished 替换原文并清空 polished |
| **AI 润色（真实 DeepSeek Key，走界面按钮 + CDP 验证）** | 口语「我今天想到比较好的点子。我说的是，对。啊，就是…」→「我今天想到一个比较好的点子。我想让AI看看有没有能力帮我在全网搜索…」，约 2 秒 |
| 打包 exe（`dist\idea_forever\idea_forever.exe`，PyInstaller 6.22.3 onedir） | 启动正常：日志「Api 初始化完成 / 热键线程已启动：Ctrl+Alt+Space，注册成功=True」，CDP 读到列表 6 条、点开详情、`AI 润色` 按钮可见，窗口图标为定制图标；C 盘 TEMP 无 `_MEI*`、`%LOCALAPPDATA%` 无 pyinstaller 缓存 |
| 对着 Realtek 麦克风说话 | **未验证**：外放声音几乎没进麦克风（`tools\mic_diag.py` 响度比 0.8），没法用外放模拟；麦克风本身能录到声音（`tools\mic_check.py` RMS 0.0031） |

实跑中发现并已修的问题：

- VAD 把短句整段当静音滤掉（麦克风电平低，RMS≈0.003）→ 转写前做增益归一（峰值拉到 0.5，最多 30 倍）+ VAD 阈值 0.5→0.35。
- 热键注册失败后没有备选 → 依次尝试 `Ctrl+Alt+Space` / `Ctrl+Shift+I` / `Ctrl+Alt+I` / `Ctrl+Shift+F9`。
- 同进程切换模型报 `bad allocation` → 加载新模型前先放掉旧模型并 `gc.collect()`。
- 输入设备不接受 16 kHz（「立体声混音」报 PaError -9996）→ 退回设备默认采样率，写入前线性重采样到 16k。

还没验证的：用真实 Key 跑 AI 充实 / DeepSeek 语音识别（实时 + 定稿）/ 通义实时识别（链路都用本地假服务验证过；润色已用真实 Key 跑通）、对着内置麦克风说话（原因见上）。

## 版本管理

`git`（本仓库）；基线提交 `57a5efa`，之后是「AI 润色 + DeepSeek 分段实时」这一次提交。
