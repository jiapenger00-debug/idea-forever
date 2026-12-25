"""idea forever 入口：创建窗口、启动全局热键。"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

INSTALL_HINT = """缺少依赖：{name}

先按 README 的「安装」建好 Python 3.12 虚拟环境并装依赖：

    uv venv --python 3.12 .venv
    .venv\\Scripts\\activate
    uv pip install -r requirements.txt
"""


def _resource_dir() -> Path:
    """打包成 exe 后资源在 _MEIPASS 里，源码运行在项目目录。"""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).parent


def _setup_logging() -> logging.Logger:
    from idea_forever import config

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        filename=str(config.app_dir() / "app_run.log"),
        encoding="utf-8",
    )
    return logging.getLogger("idea_forever.app")


def main() -> int:
    log = _setup_logging()
    log.info("启动，Python %s", sys.version.split()[0])

    # 临时文件（WebView2 崩溃转储、Python 临时文件）也落到项目 data\tmp，不写 C 盘。
    from idea_forever import config

    temp_dir = config.app_dir() / "tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    os.environ["TMP"] = str(temp_dir)
    os.environ["TEMP"] = str(temp_dir)
    log.info("临时目录：%s", temp_dir)

    try:
        import webview
    except ImportError:
        print(INSTALL_HINT.format(name="pywebview"))
        return 1

    try:
        from idea_forever import config
        from idea_forever.api import Api
    except ImportError as exc:
        print(INSTALL_HINT.format(name=exc.name or "依赖"))
        return 1

    try:
        api = Api()
    except Exception as exc:  # noqa: BLE001
        log.exception("Api 初始化失败")
        print(f"初始化失败：{exc}")
        return 1
    log.info("Api 初始化完成")

    window = webview.create_window(
        "idea forever",
        str(_resource_dir() / "idea_forever" / "web" / "index.html"),
        js_api=api,
        width=1180,
        height=760,
        min_size=(920, 600),
    )
    log.info("窗口对象已创建")

    api.start_hotkey()
    hotkey = api.hotkey_info()
    log.info("热键线程已启动：%s，注册成功=%s", hotkey["spec"], hotkey["registered"])

    # WebView2 的用户数据目录也放进数据目录，不往 C 盘写；可用环境变量覆盖。
    storage = os.environ.get("IDEA_FOREVER_WEBVIEW_DIR") or str(config.app_dir() / "webview")
    log.info("WebView2 用户数据目录：%s", storage)
    icon_path = _resource_dir() / "assets" / "idea_forever.ico"
    webview.start(storage_path=storage, icon=str(icon_path) if icon_path.exists() else None)
    log.info("窗口已关闭，正常退出")
    return 0


if __name__ == "__main__":
    sys.exit(main())
