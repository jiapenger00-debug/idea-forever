"""配置与路径。API Key 优先存系统凭据库（keyring），拿不到就退回本地文件。"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

APP_NAME = "idea_forever"
KEYRING_SERVICE = "idea_forever"
KEYRING_USERNAME = "ai_api_key"
KEYRING_DASHSCOPE = "dashscope_api_key"

PROVIDERS: dict[str, dict[str, str]] = {
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "key_help": "API Key 在 platform.deepseek.com 的「API keys」里创建，形如 sk-…",
    },
    "qwen": {
        "label": "通义千问（Qwen）",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "key_help": "API Key 在阿里云百炼控制台 bailian.console.aliyun.com 的「API-KEY 管理」里创建。",
    },
    "custom": {
        "label": "自定义（OpenAI 兼容）",
        "base_url": "",
        "model": "",
        "key_help": "填写任意 OpenAI 兼容服务的 Base URL、模型名和密钥。",
    },
}

DEFAULT_HOTKEY = "Ctrl+Shift+Space"


def app_dir() -> Path:
    """所有本地数据都放在项目目录下的 data/ 里，不往 C 盘写。

    默认是 <项目根>/data；需要换位置时设环境变量 IDEA_FOREVER_DATA_DIR。
    """
    override = os.environ.get("IDEA_FOREVER_DATA_DIR")
    if override:
        path = Path(override)
    elif getattr(sys, "frozen", False):
        path = Path(sys.executable).resolve().parent / "data"
    else:
        path = Path(__file__).resolve().parent.parent / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def hf_home() -> Path:
    """huggingface_hub 的缓存也放进数据目录，避免写到用户目录。"""
    path = app_dir() / "hf"
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return app_dir() / "ideas.db"


def models_dir() -> Path:
    path = app_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def exports_dir() -> Path:
    path = app_dir() / "exports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_path() -> Path:
    return app_dir() / "config.json"


@dataclass
class Config:
    provider: str = "deepseek"
    base_url: str = "https://api.deepseek.com/v1"
    model: str = "deepseek-chat"
    whisper_model: str = "small"
    language: str = "zh"
    # 语音识别定稿引擎：auto（有 DeepSeek Key 就用 DeepSeek ASR）/ local（只用本地 Whisper）/ deepseek（强制）
    asr_engine: str = "auto"

    @classmethod
    def load(cls) -> "Config":
        path = config_path()
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        valid = {f.name for f in fields(cls)}
        return cls(**{key: value for key, value in data.items() if key in valid})

    def save(self) -> None:
        config_path().write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8"
        )


def _key_file() -> Path:
    return app_dir() / "api_key.txt"


def get_api_key() -> str:
    try:
        import keyring

        value = keyring.get_password(KEYRING_SERVICE, KEYRING_USERNAME)
        if value:
            return value.strip()
    except Exception:  # keyring 后端缺失或被禁用
        pass
    try:
        return _key_file().read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def get_dashscope_key() -> str:
    """通义实时语音识别用的 DashScope Key（和 AI 的 Key 分开存）。"""
    try:
        import keyring

        value = keyring.get_password(KEYRING_SERVICE, KEYRING_DASHSCOPE)
        if value:
            return value.strip()
    except Exception:  # noqa: BLE001
        pass
    try:
        return (app_dir() / "dashscope_key.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def set_dashscope_key(value: str) -> str:
    """保存 DashScope Key，返回存放位置：keyring / file / none。"""
    value = (value or "").strip()
    path = app_dir() / "dashscope_key.txt"
    if not value:
        try:
            import keyring

            keyring.delete_password(KEYRING_SERVICE, KEYRING_DASHSCOPE)
        except Exception:  # noqa: BLE001
            pass
        path.unlink(missing_ok=True)
        return "none"
    try:
        import keyring

        keyring.set_password(KEYRING_SERVICE, KEYRING_DASHSCOPE, value)
        path.unlink(missing_ok=True)
        return "keyring"
    except Exception:  # noqa: BLE001
        path.write_text(value, encoding="utf-8")
        return "file"


def set_api_key(value: str) -> str:
    """保存 Key，返回实际存放位置：keyring / file / none。"""
    value = (value or "").strip()
    if not value:
        _delete_api_key()
        return "none"
    try:
        import keyring

        keyring.set_password(KEYRING_SERVICE, KEYRING_USERNAME, value)
        _key_file().unlink(missing_ok=True)
        return "keyring"
    except Exception:
        _key_file().write_text(value, encoding="utf-8")
        return "file"


def _delete_api_key() -> None:
    try:
        import keyring

        keyring.delete_password(KEYRING_SERVICE, KEYRING_USERNAME)
    except Exception:
        pass
    _key_file().unlink(missing_ok=True)
