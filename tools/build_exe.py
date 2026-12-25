"""构建 exe：PyInstaller onedir（文件夹 + exe）。

用法（在项目目录下）：
    .venv\Scripts\python.exe tools\build_exe.py            # 增量构建
    .venv\Scripts\python.exe tools\build_exe.py --clean    # 从零重建

产物：
    dist\idea_forever\idea_forever.exe   + _internal\（运行库）
数据目录在 exe 同级的 data\（首次启动自动创建）。

为什么不用 onefile：单文件版每次启动都要把运行库解压到临时目录（慢，
而且默认落在 C 盘 TEMP），onedir 不写临时目录、启动快。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    clean = "--clean" in sys.argv
    dist = ROOT / "dist" / "idea_forever"
    if clean and dist.exists():
        # 只删构建产物，不动 exe 同级的 data/（用户数据）
        for name in ("idea_forever.exe", "_internal"):
            target = dist / name
            if target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()

    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--windowed",
        "--name", "idea_forever",
        "--icon", str(ROOT / "assets" / "idea_forever.ico"),
        "--add-data", f"{ROOT / 'idea_forever' / 'web'}{os.pathsep}idea_forever/web",
        "--add-data", f"{ROOT / 'assets'}{os.pathsep}assets",
        "--collect-all", "webview",
        "--collect-all", "sounddevice",
        "--hidden-import", "keyring.backends.Windows",
        # 本地 Whisper 依赖不进包（默认走 DeepSeek 语音识别）
        "--exclude-module", "faster_whisper",
        "--exclude-module", "ctranslate2",
        "--exclude-module", "av",
        "--exclude-module", "tokenizers",
        "--exclude-module", "onnxruntime",
        "--exclude-module", "huggingface_hub",
        "--exclude-module", "torch",
        "--exclude-module", "matplotlib",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
    ]
    if clean:
        args.append("--clean")
    args.append(str(ROOT / "app.py"))

    print("PyInstaller", " ".join(args[:4]), "...")
    result = subprocess.run(args, cwd=str(ROOT))
    if result.returncode != 0:
        print("构建失败")
        return result.returncode

    exe = dist / "idea_forever.exe"
    total = sum(f.stat().st_size for f in dist.rglob("*") if f.is_file())
    print(f"完成：{exe}（{exe.stat().st_size / 1e6:.1f} MB）")
    print(f"目录总大小：{total / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
