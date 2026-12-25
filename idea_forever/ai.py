"""调用 OpenAI 兼容接口（DeepSeek / 通义千问 / 自定义），把灵感充实成说明 + 落地方案。"""

from __future__ import annotations

from urllib.parse import urlsplit

import requests

from . import config, prompt


class AIError(Exception):
    """给用户看的中文错误。"""


def _endpoint(base_url: str) -> str:
    trimmed = (base_url or "").strip().rstrip("/")
    if not trimmed:
        raise AIError("接口地址是空的，请到「设置」里填写。")
    if "://" not in trimmed:
        trimmed = "https://" + trimmed
    if not trimmed.endswith("/chat/completions"):
        trimmed += "/chat/completions"
    return trimmed


def _is_local_host(host: str) -> bool:
    host = host.lower()
    if host in ("localhost", "::1", "[::1]") or host.endswith(".local"):
        return True
    parts = host.split(".")
    if len(parts) != 4:
        return False
    try:
        octets = [int(part) for part in parts]
    except ValueError:
        return False
    if octets[0] in (127, 10):
        return True
    if octets[0] == 192:
        return octets[1] == 168
    if octets[0] == 172:
        return 16 <= octets[1] <= 31
    return False


def _check_scheme(url: str) -> None:
    """公网地址只接受 HTTPS；明文 HTTP 仅限本机 / 局域网自建服务。"""
    if not url.startswith("http://"):
        return
    host = urlsplit(url).hostname or ""
    if not _is_local_host(host):
        raise AIError("公网地址必须用 HTTPS，请到「设置」里改接口地址。")


def _error_message(response: requests.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        text = (response.text or "").strip()
        return text[:200] if text else "没有错误详情"
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
        if data.get("message"):
            return str(data["message"])
    return str(data)[:200]


def chat(
    messages: list[dict[str, str]],
    cfg: config.Config,
    api_key: str,
    timeout: int = 180,
) -> str:
    api_key = (api_key or "").strip()
    if not api_key:
        raise AIError("还没有配置 API Key，请到「设置」里填写。")
    model = (cfg.model or "").strip()
    if not model:
        raise AIError("模型名是空的，请到「设置」里填写。")

    url = _endpoint(cfg.base_url)
    _check_scheme(url)

    payload = {"model": model, "messages": messages, "temperature": 0.7, "stream": False}
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=timeout)
    except requests.RequestException as exc:
        raise AIError(f"网络请求失败：{exc}") from exc

    if response.status_code >= 300:
        raise AIError(
            f"AI 服务返回错误（HTTP {response.status_code}）：{_error_message(response)}"
        )

    try:
        data = response.json()
    except ValueError as exc:
        raise AIError("AI 返回的数据不是 JSON。") from exc

    content = ""
    choices = data.get("choices") if isinstance(data, dict) else None
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        message = choices[0].get("message")
        if isinstance(message, dict):
            content = str(message.get("content") or "")
    content = content.strip()
    if not content:
        raise AIError("AI 没有返回内容，可以再试一次。")
    return content


def enrich(
    content: str, instruction: str, cfg: config.Config, api_key: str
) -> tuple[str, str]:
    """返回（灵感充实, 落地方案）。"""
    raw = chat(
        [
            {"role": "system", "content": prompt.SYSTEM_PROMPT},
            {"role": "user", "content": prompt.build_user_message(content, instruction)},
        ],
        cfg,
        api_key,
    )
    return prompt.split_sections(raw)


POLISH_PROMPT = """你是中文速记编辑。用户给的是语音转写的口语文本，可能有口头禅、重复、错别字、缺少标点。
请把它整理成通顺的书面文字：
- 去掉「嗯、呃、那个、就是说」这类口头禅和重复
- 补全标点，按语义分段（最多 3 段）
- 修正同音错别字；不确定的地方保留原样，不要编造没说过的内容
- 保持第一人称和原意，不扩写、不评论
只输出整理后的文本，不要任何解释或前后缀。"""


def polish(content: str, cfg: config.Config, api_key: str) -> str:
    """把口语化的转写整成通顺的书面文字。"""
    reply = chat(
        [
            {"role": "system", "content": POLISH_PROMPT},
            {"role": "user", "content": content},
        ],
        cfg,
        api_key,
        timeout=120,
    )
    return reply.strip()


def test_connection(cfg: config.Config, api_key: str) -> str:
    reply = chat(
        [{"role": "user", "content": "请只回复两个字：正常"}], cfg, api_key, timeout=60
    )
    return reply[:40]
