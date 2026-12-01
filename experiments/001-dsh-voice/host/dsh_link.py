"""Talk to DeepSeek Harness through its Python SDK.

The SDK starts a bundled `dsh` runtime and reuses it until the context manager
exits, so the bridge keeps one link open for the whole device session. It runs an
isolated profile with its own DSH home, which keeps device conversations out of
the desktop app's history. See the installed documentation:
`docs/user/guide/python-sdk.md` in the DSH package.

`deepseek-harness-sdk` is imported lazily so the bridge and its tests run without
the SDK installed.
"""

from __future__ import annotations

import logging
from pathlib import Path

LOG = logging.getLogger("dsh-voice.link")


class LinkError(Exception):
    """The SDK is missing or the harness refused the request."""


class DshLink:
    def __init__(
        self,
        provider: str = "deepseek-official",
        model: str = "deepseek-v4-flash",
        dsh_home: str | Path | None = None,
        cwd: str | Path | None = None,
        profile: str = "sdk-minimal",
        max_tokens: int = 8192,
        system_prompt: str | None = None,
    ) -> None:
        self.provider = provider
        self.model = model
        self.dsh_home = str(Path(dsh_home).expanduser().resolve()) if dsh_home else None
        self.cwd = str(Path(cwd).expanduser().resolve()) if cwd else None
        self.profile = profile
        self.max_tokens = max_tokens
        self.system_prompt = system_prompt
        self._harness = None

    def _ensure_harness(self):
        if self._harness is not None:
            return self._harness
        try:
            from deepseek_harness import DeepSeekHarness
        except ImportError as error:
            raise LinkError(
                "deepseek-harness-sdk is not installed; run: pip install deepseek-harness-sdk"
            ) from error
        if not self.dsh_home:
            raise LinkError("dsh_home is required for an isolated SDK profile")
        kwargs = {
            "provider": self.provider,
            "model": self.model,
            "max_tokens": self.max_tokens,
            "profile": self.profile,
            "dsh_home": self.dsh_home,
        }
        if self.cwd:
            kwargs["cwd"] = self.cwd
        if self.system_prompt:
            kwargs["system_prompt"] = self.system_prompt
        LOG.info("starting harness: profile=%s home=%s", self.profile, self.dsh_home)
        self._harness = DeepSeekHarness(**kwargs)
        self._harness.__enter__()
        return self._harness

    def ask(self, prompt: str, session_id: str) -> str:
        harness = self._ensure_harness()
        try:
            result = harness.run(prompt, session_id=session_id)
        except Exception as error:  # the SDK surfaces runtime failures loosely
            raise LinkError(f"harness.run failed: {error}") from error
        answer = getattr(result, "final_response", None)
        if not isinstance(answer, str):
            raise LinkError("harness returned no final_response")
        return answer.strip()

    def close(self) -> None:
        if self._harness is not None:
            try:
                self._harness.__exit__(None, None, None)
            except Exception as error:  # closing must not mask the original failure
                LOG.warning("harness close failed: %s", error)
            finally:
                self._harness = None


class TranscriptLink:
    """Bring-up stage two: echo the transcript so STT and layout can be checked
    together, without an API key or a DSH instance."""

    def ask(self, prompt: str, session_id: str) -> str:
        return f"识别结果：{prompt}\n\n这是 --stt-only 模式的回声，用来单独验证语音识别与中文排版。\n去掉该参数即交给本地 DSH。"

    def close(self) -> None:
        return


class EchoLink:
    """Deterministic stand-in used by --echo so the plumbing can be tested."""

    def ask(self, prompt: str, session_id: str) -> str:
        return (
            "这是桥接进程的回声回答，用来验证「录音 → 上传 → 渲染 → 显示」整条链路。\n\n"
            f"会话：{session_id}\n\n"
            f"收到的问题：{prompt}\n\n"
            "把 --echo 去掉，就会交给本地 DSH 实例处理。"
        )

    def close(self) -> None:
        return
