"""通义实时流式识别（Qwen）链路测试：假 dashscope SDK + 假声卡。

验证：load_model → start → 音频帧真的发给 Recognition → on_event 句子累积（半句→整句）
→ stop 触发 on_complete → 返回定稿文本 → last_recording 有音频。

用法：
    .venv\\Scripts\\python.exe tools\\e2e_qwen_mock_test.py
"""

from __future__ import annotations

import sys
import threading
import time
import types
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

SENTENCE = "今天想到一个点子,用语音记录灵感,说完就存下来。"


class FakeRecognition:
    instances: list["FakeRecognition"] = []

    def __init__(self, model, callback, format, sample_rate, **kwargs):
        self.model = model
        self.callback = callback
        self.format = format
        self.sample_rate = sample_rate
        self.kwargs = kwargs
        self.frames: list[int] = []
        self.started = False
        self.stopped = False
        FakeRecognition.instances.append(self)

    def start(self):
        self.started = True
        self.callback.on_open()

    def send_audio_frame(self, pcm: bytes):
        self.frames.append(len(pcm))

    def stop(self):
        self.stopped = True

        class _Result:
            def __init__(self, sentence):
                self._sentence = sentence

            def get_sentence(self):
                return self._sentence

        half = SENTENCE[: len(SENTENCE) // 2]
        self.callback.on_event(_Result({"text": half, "sentence_end": False}))
        self.callback.on_event(_Result({"text": SENTENCE, "sentence_end": True}))
        self.callback.on_complete()


class FakeCallbackBase:
    def on_open(self):
        pass

    def on_event(self, result):
        pass

    def on_complete(self):
        pass

    def on_error(self, result):
        pass

    def on_close(self):
        pass


class FakeInputStream:
    def __init__(self, callback, samplerate=16000, channels=1, dtype="float32", **_kwargs):
        self.callback = callback
        self.samplerate = samplerate
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        chunk = np.full(int(self.samplerate * 0.1), 0.05, dtype=np.float32).reshape(-1, 1)
        for _ in range(10):
            if self._stop.is_set():
                break
            self.callback(chunk, chunk.shape[0], None, None)
            time.sleep(0.02)

    def stop(self):
        self._stop.set()

    def close(self):
        pass


def install_fakes() -> None:
    dashscope = types.ModuleType("dashscope")
    dashscope.api_key = ""
    audio = types.ModuleType("dashscope.audio")
    asr = types.ModuleType("dashscope.audio.asr")
    asr.Recognition = FakeRecognition
    asr.RecognitionCallback = FakeCallbackBase
    audio.asr = asr
    dashscope.audio = audio
    sys.modules["dashscope"] = dashscope
    sys.modules["dashscope.audio"] = audio
    sys.modules["dashscope.audio.asr"] = asr

    sd = types.ModuleType("sounddevice")
    sd.InputStream = FakeInputStream
    sys.modules["sounddevice"] = sd


def main() -> int:
    install_fakes()

    from idea_forever import config
    from idea_forever.asr_qwen import QwenTranscriber

    config.get_dashscope_key = lambda: "test-key"  # 进程内替换，不写 keyring

    transcriber = QwenTranscriber(language="zh")
    if not transcriber.load_model():
        print("load_model 失败：", transcriber.snapshot())
        return 2
    print("加载：", transcriber.snapshot())

    ok, message = transcriber.start()
    print("开始：", ok, message)
    if not ok:
        return 3

    time.sleep(0.6)
    mid = transcriber.snapshot()["text"]
    print("录音中（还没句子）：", repr(mid))

    final = transcriber.stop()
    print("定稿：", final)
    print("状态：", transcriber.snapshot()["state"])

    recognition = FakeRecognition.instances[-1]
    print("Recognition 参数：model=", recognition.model, "format=", recognition.format,
          "sample_rate=", recognition.sample_rate, "kwargs=", recognition.kwargs)
    print("发送的音频帧数：", len(recognition.frames), "首帧字节：", recognition.frames[0] if recognition.frames else 0)
    audio = transcriber.last_recording()
    print("存档音频样本数：", audio.size)

    ok = (
        final == SENTENCE
        and recognition.started
        and recognition.stopped
        and len(recognition.frames) > 0
        and audio.size > 0
        and recognition.model == "paraformer-realtime-v2"
    )
    print("结论：", "通过" if ok else "不通过")
    return 0 if ok else 4


if __name__ == "__main__":
    raise SystemExit(main())
