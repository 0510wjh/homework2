"""大模型客户端：复用 Homework1 的 llm_call，必要时使用内部等价实现。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
import os
import sys

from .core import ConfigurationError

BASE_URL = "https://api.deepseek.com/v1/chat/completions"


def _load_env_files() -> None:
    """加载 .env：工作流自己的 .env 或 Homework1 的 .env。"""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    here = Path(__file__).resolve().parent.parent
    candidates = [
        here / ".env",
        here.parent / "code_explain_agent" / ".env",
        Path.cwd() / ".env",
    ]
    for path in candidates:
        if path.is_file():
            load_dotenv(path, override=False)
            break


def _hw1_llm_call(messages: List[Dict[str, str]]) -> str:
    """直接复用项目1的 llm_call。"""
    root = Path(__file__).resolve().parents[2]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    root_env = root / "code_explain_agent" / ".env"
    if root_env.is_file():
        try:
            from dotenv import load_dotenv

            load_dotenv(root_env, override=False)
        except ImportError:
            pass
    from code_explain_agent.main import llm_call  # type: ignore

    return llm_call(messages)


def _internal_llm_call(messages: List[Dict[str, str]]) -> str:
    """项目1不在旁边时使用的等价实现。"""
    try:
        import requests
    except ImportError as exc:  # pragma: no cover - 依赖缺失时才触发
        raise ConfigurationError(
            "缺少 requests 依赖，请执行：pip install -r requirements.txt"
        ) from exc

    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        raise ConfigurationError(
            "未找到 DEEPSEEK_API_KEY。请复制 .env.example 为 .env 并填写 Key，"
            "或放在 Homework1 的 code_explain_agent/.env 中。"
        )
    resp = requests.post(
        BASE_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={"model": "deepseek-chat", "messages": messages, "temperature": 0.3},
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


class LLMClient:
    """统一的大模型调用入口。

    ``call_fn`` 用于依赖注入（例如测试中注入 Mock）；不传时优先调用
    Homework1 的 ``llm_call``，保证和作业1使用同一套 API 配置。
    """

    def __init__(
        self,
        call_fn: Optional[Callable[[List[Dict[str, str]]], str]] = None,
        model: str = "deepseek-chat",
    ) -> None:
        self.call_fn = call_fn
        self.model = model
        _load_env_files()

    def chat(self, messages: List[Dict[str, str]], **kwargs: Any) -> str:
        if self.call_fn is not None:
            return self.call_fn(messages)
        api_key = os.getenv("DEEPSEEK_API_KEY")
        if not api_key:
            raise ConfigurationError(
                "未找到 DEEPSEEK_API_KEY。请复制 .env.example 为 .env 并填写 Key，"
                "或确保 Homework1 的 code_explain_agent/.env 存在。"
            )
        try:
            return _hw1_llm_call(messages)
        except ImportError:
            return _internal_llm_call(messages)
