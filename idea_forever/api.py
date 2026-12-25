"""给前端调的 JS 桥。所有方法都返回可 JSON 序列化的值。

pywebview 在界面线程里执行这些方法，所以耗时操作一律放后台线程，
前端用轮询（get_state / get_ai_status / get_test_status）取结果，界面不会卡住。
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from . import ai, asr_cloud, config, prompt, store


class Api:
    def __init__(self) -> None:
        # 重要：pywebview 生成 JS 桥时会递归遍历 js_api 对象上所有「非下划线开头」的属性，
        # 挂上 window / transcriber 这类大对象会让遍历卡死（表现为窗口一直「未响应」）。
        # 所以这里的实例属性一律用下划线开头，方法保持公开。
        self._cfg = config.Config.load()
        self._hotkey_spec = config.DEFAULT_HOTKEY
        self._hotkey_ok = False

        self._lock = threading.Lock()
        self._record_lock = threading.Lock()
        self._ai_jobs: dict[int, dict[str, str]] = {}
        self._polish_jobs: dict[int, dict[str, str]] = {}
        self._test_job: dict[str, str] = {"state": "idle", "message": ""}

        store.init_db()
        logging.getLogger("idea_forever.api").info("数据库就绪：%s", config.db_path())

        self._transcriber = self._build_transcriber()

    def _build_transcriber(self):
        """按 asr_engine 选转写器：qwen=通义流式；local=本地 Whisper（需模型）；其余=DeepSeek 分段实时。"""
        engine = self._cfg.asr_engine
        if engine == "qwen":
            from .asr_qwen import QwenTranscriber

            transcriber = QwenTranscriber(language=self._cfg.language)
            transcriber.load_model()
            return transcriber
        if engine == "local":
            from .asr import LiveTranscriber

            transcriber = LiveTranscriber(
                model_name=self._cfg.whisper_model, language=self._cfg.language
            )
            threading.Thread(target=transcriber.load_model, name="model-loader", daemon=True).start()
            return transcriber
        from .asr_deepseek import DeepSeekTranscriber

        transcriber = DeepSeekTranscriber(base_url=self._deepseek_base_url())
        transcriber.load_model()
        return transcriber

    # ---------- 热键 ----------

    def start_hotkey(self) -> None:
        from .hotkey import start_hotkey

        registered = start_hotkey(self._hotkey_spec, self._on_hotkey)
        self._hotkey_ok = bool(registered)
        if registered:
            self._hotkey_spec = registered

    def hotkey_info(self) -> dict:
        return {"spec": self._hotkey_spec, "registered": self._hotkey_ok}

    def reload_model(self) -> dict:
        """模型加载失败后，让界面可以点一下重试。"""
        threading.Thread(
            target=self._transcriber.load_model,
            args=(self._cfg.whisper_model,),
            name="model-reload",
            daemon=True,
        ).start()
        return {"ok": True, "error": ""}

    def _on_hotkey(self) -> None:
        threading.Thread(target=self._toggle_recording, name="hotkey-toggle", daemon=True).start()

    def _toggle_recording(self) -> None:
        if self._transcriber.snapshot()["state"] == "recording":
            self.stop_recording()
        else:
            self.start_recording()

    # ---------- 录音 ----------

    def get_state(self) -> dict:
        snapshot = self._transcriber.snapshot()
        return {
            "asr_state": snapshot["state"],
            "asr_error": snapshot["error"],
            "asr_note": snapshot["note"],
            "recording": snapshot["state"] == "recording",
            "text": snapshot["text"],
            "hotkey": self._hotkey_spec,
            "hotkey_ok": self._hotkey_ok,
        }

    def start_recording(self) -> dict:
        ok, message = self._transcriber.start()
        return {"ok": ok, "error": message}

    def stop_recording(self) -> dict:
        # 热键和按钮可能同时按下：加锁保证同一次录音只存一条。
        with self._record_lock:
            if self._transcriber.snapshot()["state"] != "recording":
                return {"ok": False, "idea": None, "error": "没有在录音"}
            text = self._transcriber.stop()
            audio = self._transcriber.last_recording()

        source = getattr(self._transcriber, "SOURCE_NAME", "local")
        if audio.size:
            try:
                asr_cloud.save_recording(audio)
            except OSError as exc:
                logging.getLogger("idea_forever.api").warning("保存录音失败：%s", exc)
            if source == "local" and self._deepseek_asr_ready():
                try:
                    text = asr_cloud.transcribe(audio, config.get_api_key(), self._deepseek_base_url())
                    source = "deepseek"
                except asr_cloud.ASRError as exc:
                    logging.getLogger("idea_forever.api").warning("DeepSeek 语音识别失败，用本地结果：%s", exc)

        if not text.strip():
            return {"ok": False, "idea": None, "error": "没有识别到文字"}
        try:
            idea = store.add_idea(text)
        except ValueError as exc:
            return {"ok": False, "idea": None, "error": str(exc)}
        return {"ok": True, "idea": self._decorate(idea), "error": "", "asr_source": source}

    def _deepseek_asr_ready(self) -> bool:
        if self._cfg.asr_engine == "local":
            return False
        if not config.get_api_key():
            return False
        if self._cfg.asr_engine == "deepseek":
            return True
        return self._cfg.provider == "deepseek"

    def _deepseek_base_url(self) -> str:
        if self._cfg.provider == "deepseek":
            return self._cfg.base_url
        return asr_cloud.DEFAULT_BASE_URL

    # ---------- 灵感 ----------

    def list_ideas(self, query: str = "", status: str = "") -> list[dict]:
        ideas = store.list_ideas(query, status)
        for idea in ideas:
            done, total = prompt.checklist_progress(idea.get("plan", ""))
            idea["progress"] = {"done": done, "total": total}
        return ideas

    def get_idea(self, idea_id: int) -> dict | None:
        return self._decorate(store.get_idea(int(idea_id)))

    def create_idea(self, content: str, tags: list[str] | None = None) -> dict:
        try:
            idea = store.add_idea(content, tags or [])
        except ValueError as exc:
            return {"ok": False, "idea": None, "error": str(exc)}
        return {"ok": True, "idea": self._decorate(idea), "error": ""}

    def update_idea(self, idea_id: int, content: str, tags: list[str] | None = None) -> dict:
        try:
            idea = store.update_idea(int(idea_id), content, tags)
        except ValueError as exc:
            return {"ok": False, "idea": None, "error": str(exc)}
        if idea is None:
            return {"ok": False, "idea": None, "error": "这条灵感不存在"}
        return {"ok": True, "idea": self._decorate(idea), "error": ""}

    def delete_idea(self, idea_id: int) -> dict:
        if not store.delete_idea(int(idea_id)):
            return {"ok": False, "error": "这条灵感不存在"}
        return {"ok": True, "error": ""}

    def set_pinned(self, idea_id: int, pinned: bool) -> dict:
        idea = store.set_pinned(int(idea_id), bool(pinned))
        if idea is None:
            return {"ok": False, "idea": None, "error": "这条灵感不存在"}
        return {"ok": True, "idea": self._decorate(idea), "error": ""}

    def set_status(self, idea_id: int, status: str) -> dict:
        try:
            idea = store.set_status(int(idea_id), status)
        except ValueError as exc:
            return {"ok": False, "idea": None, "error": str(exc)}
        if idea is None:
            return {"ok": False, "idea": None, "error": "这条灵感不存在"}
        return {"ok": True, "idea": self._decorate(idea), "error": ""}

    def toggle_step(self, idea_id: int, line_index: int, done: bool) -> dict:
        idea = store.get_idea(int(idea_id))
        if idea is None:
            return {"ok": False, "idea": None, "error": "这条灵感不存在"}
        plan = prompt.toggle_checklist(idea["plan"], int(line_index), bool(done))
        updated = store.set_plan(int(idea_id), plan)
        return {"ok": True, "idea": self._decorate(updated), "error": ""}

    def export_idea(self, idea_id: int) -> dict:
        idea = store.get_idea(int(idea_id))
        if idea is None:
            return {"ok": False, "error": "这条灵感不存在"}
        path = config.exports_dir() / f"idea-{idea['id']}.md"
        try:
            path.write_text(store.export_markdown(idea), encoding="utf-8")
        except OSError as exc:
            return {"ok": False, "error": f"导出失败：{exc}"}
        return {"ok": True, "path": str(path)}

    # ---------- AI 充实 ----------

    def enrich_idea(self, idea_id: int, instruction: str = "") -> dict:
        idea_id = int(idea_id)
        idea = store.get_idea(idea_id)
        if idea is None:
            return {"ok": False, "error": "这条灵感不存在"}
        if not idea["content"].strip():
            return {"ok": False, "error": "灵感内容是空的，先写点什么"}
        api_key = config.get_api_key()
        if not api_key:
            return {"ok": False, "error": "还没有配置 API Key，请到「设置」里填写。"}

        with self._lock:
            if self._ai_jobs.get(idea_id, {}).get("state") == "running":
                return {"ok": False, "error": "正在生成中"}
            self._ai_jobs[idea_id] = {"state": "running", "message": ""}

        threading.Thread(
            target=self._run_enrich,
            args=(idea_id, idea["content"], instruction or "", api_key),
            name=f"enrich-{idea_id}",
            daemon=True,
        ).start()
        return {"ok": True, "error": ""}

    def _run_enrich(self, idea_id: int, content: str, instruction: str, api_key: str) -> None:
        try:
            enriched, plan = ai.enrich(content, instruction, self._cfg, api_key)
            store.save_ai_result(idea_id, enriched, plan)
            job = {"state": "done", "message": ""}
        except ai.AIError as exc:
            job = {"state": "error", "message": str(exc)}
        except Exception as exc:  # noqa: BLE001
            job = {"state": "error", "message": f"生成失败：{exc}"}
        with self._lock:
            self._ai_jobs[idea_id] = job

    def get_ai_status(self, idea_id: int) -> dict:
        with self._lock:
            return dict(self._ai_jobs.get(int(idea_id), {"state": "idle", "message": ""}))

    # ---------- AI 润色 ----------

    def polish_idea(self, idea_id: int) -> dict:
        idea_id = int(idea_id)
        idea = store.get_idea(idea_id)
        if idea is None:
            return {"ok": False, "error": "这条灵感不存在"}
        if not idea["content"].strip():
            return {"ok": False, "error": "灵感内容是空的"}
        api_key = config.get_api_key()
        if not api_key:
            return {"ok": False, "error": "还没有配置 API Key，请到「设置」里填写。"}
        with self._lock:
            if self._polish_jobs.get(idea_id, {}).get("state") == "running":
                return {"ok": False, "error": "正在润色中"}
            self._polish_jobs[idea_id] = {"state": "running", "message": ""}
        threading.Thread(
            target=self._run_polish,
            args=(idea_id, idea["content"], api_key),
            name=f"polish-{idea_id}",
            daemon=True,
        ).start()
        return {"ok": True, "error": ""}

    def _run_polish(self, idea_id: int, content: str, api_key: str) -> None:
        try:
            polished = ai.polish(content, self._cfg, api_key)
            store.set_polished(idea_id, polished)
            job = {"state": "done", "message": ""}
        except ai.AIError as exc:
            job = {"state": "error", "message": str(exc)}
        except Exception as exc:  # noqa: BLE001
            job = {"state": "error", "message": f"润色失败：{exc}"}
        with self._lock:
            self._polish_jobs[idea_id] = job

    def get_polish_status(self, idea_id: int) -> dict:
        with self._lock:
            return dict(self._polish_jobs.get(int(idea_id), {"state": "idle", "message": ""}))

    def apply_polished(self, idea_id: int) -> dict:
        idea_id = int(idea_id)
        idea = store.get_idea(idea_id)
        if idea is None:
            return {"ok": False, "idea": None, "error": "这条灵感不存在"}
        polished = (idea.get("polished") or "").strip()
        if not polished:
            return {"ok": False, "idea": None, "error": "还没有润色结果"}
        updated = store.update_idea(idea_id, polished, idea.get("tags") or [])
        store.set_polished(idea_id, "")
        return {"ok": True, "idea": self._decorate(store.get_idea(idea_id) or updated), "error": ""}

    def discard_polished(self, idea_id: int) -> dict:
        idea = store.set_polished(int(idea_id), "")
        if idea is None:
            return {"ok": False, "idea": None, "error": "这条灵感不存在"}
        return {"ok": True, "idea": self._decorate(idea), "error": ""}

    # ---------- 设置 ----------

    def get_settings(self) -> dict:
        api_key = config.get_api_key()
        hint = f"{api_key[:6]}…{api_key[-4:]}" if len(api_key) > 12 else ""
        return {
            "provider": self._cfg.provider,
            "base_url": self._cfg.base_url,
            "model": self._cfg.model,
            "whisper_model": self._cfg.whisper_model,
            "asr_engine": self._cfg.asr_engine,
            "has_dashscope_key": bool(config.get_dashscope_key()),
            "has_api_key": bool(api_key),
            "api_key_hint": hint,
            "providers": config.PROVIDERS,
            "hotkey": self._hotkey_spec,
        }

    def save_settings(
        self,
        provider: str,
        base_url: str,
        model: str,
        api_key: str = "",
        whisper_model: str = "",
        asr_engine: str = "",
        dashscope_key: str = "",
    ) -> dict:
        provider = provider if provider in config.PROVIDERS else "custom"
        preset = config.PROVIDERS[provider]

        old_whisper = self._cfg.whisper_model
        self._cfg.provider = provider
        self._cfg.base_url = (base_url or "").strip() or preset["base_url"]
        self._cfg.model = (model or "").strip() or preset["model"]
        self._cfg.whisper_model = (whisper_model or "").strip() or old_whisper
        engine = (asr_engine or "").strip()
        old_engine = self._cfg.asr_engine
        if engine in ("auto", "local", "deepseek", "qwen"):
            self._cfg.asr_engine = engine

        try:
            self._cfg.save()
        except OSError as exc:
            return {"ok": False, "message": f"保存配置失败：{exc}"}

        message = "已保存。"
        # 留空表示「不改动」，避免打开设置页直接保存就把 Key 清掉。
        if (api_key or "").strip():
            where = config.set_api_key(api_key)
            if where == "file":
                message += "（没能写入系统凭据库，Key 保存在本地文件里）"
        if (dashscope_key or "").strip():
            config.set_dashscope_key(dashscope_key)
            if self._cfg.asr_engine == "qwen":
                self._transcriber.load_model()

        if self._cfg.asr_engine != old_engine:
            self._transcriber = self._build_transcriber()
            message += " 语音识别引擎已切换。"
        elif self._cfg.whisper_model != old_whisper:
            threading.Thread(
                target=self._transcriber.load_model,
                args=(self._cfg.whisper_model,),
                name="model-reload",
                daemon=True,
            ).start()
            message += " 语音模型正在重新加载。"

        return {"ok": True, "message": message}

    def clear_api_key(self) -> dict:
        config.set_api_key("")
        return {"ok": True, "message": "已清除 API Key。"}

    def test_ai(self) -> dict:
        with self._lock:
            if self._test_job["state"] == "running":
                return {"ok": False, "error": "正在测试"}
            self._test_job = {"state": "running", "message": ""}
        threading.Thread(target=self._run_test, name="ai-test", daemon=True).start()
        return {"ok": True, "error": ""}

    def _run_test(self) -> None:
        try:
            reply = ai.test_connection(self._cfg, config.get_api_key())
            job = {"state": "done", "message": f"连接成功，模型回复：{reply}"}
        except ai.AIError as exc:
            job = {"state": "error", "message": str(exc)}
        except Exception as exc:  # noqa: BLE001
            job = {"state": "error", "message": f"连接失败：{exc}"}
        with self._lock:
            self._test_job = job

    def get_test_status(self) -> dict:
        with self._lock:
            return dict(self._test_job)

    # ---------- 内部 ----------

    def _decorate(self, idea: dict | None) -> dict | None:
        """给一条灵感补上界面要用的派生字段。"""
        if idea is None:
            return None
        plan = idea.get("plan", "")
        done, total = prompt.checklist_progress(plan)
        idea["checklist"] = prompt.parse_checklist(plan)
        idea["plan_rest"] = prompt.markdown_without_checklist(plan)
        idea["progress"] = {"done": done, "total": total}
        return idea
