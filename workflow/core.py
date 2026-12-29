"""Workflow 核心数据结构和 Agent 基类。

这里刻意保持零第三方依赖，便于单元测试和离线 Mock 演示。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List, TYPE_CHECKING
import time

if TYPE_CHECKING:  # pragma: no cover
    from .state import WorkflowState


def now_iso() -> str:
    """本地时区的 ISO 时间字符串，用于日志和消息。"""
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class Message:
    """Agent 之间传递的一条消息。"""

    sender: str
    recipient: str
    kind: str
    payload: Dict[str, Any] = field(default_factory=dict)
    iteration: int = 0
    timestamp: str = field(default_factory=now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AgentResult:
    """Agent 一次执行的返回值。"""

    agent: str
    status: str = "done"          # done / failed
    summary: str = ""
    error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class AgentError(RuntimeError):
    """Agent 执行失败。"""


class ConfigurationError(RuntimeError):
    """缺少 API Key 等配置问题，不应盲目重试。"""


class BaseAgent(ABC):
    """所有 Agent 的基类。

    子类只需要实现 ``run(state)``。``ask`` 统一处理模型调用和重试，
    这样新增 Agent 时不用重复写错误处理逻辑。
    """

    name = "base"
    display_name = "BaseAgent"

    def __init__(self, llm: Any, retries: int = 2, retry_delay: float = 0.5) -> None:
        self.llm = llm
        self.retries = max(1, int(retries))
        self.retry_delay = max(0.0, float(retry_delay))

    @abstractmethod
    def run(self, state: "WorkflowState") -> AgentResult:
        raise NotImplementedError

    def ask(self, state: "WorkflowState", messages: List[Dict[str, str]]) -> str:
        """调用大模型；短暂异常自动重试，配置错误直接抛出。"""
        last_error: Exception | None = None
        for attempt in range(1, self.retries + 1):
            try:
                return self.llm.chat(messages)
            except Exception as exc:  # noqa: BLE001 - 保留最后一次错误向上抛
                if isinstance(exc, ConfigurationError):
                    raise
                last_error = exc
                state.log_event(
                    "llm_call_failed",
                    agent=self.name,
                    attempt=attempt,
                    error=str(exc)[:300],
                )
                if attempt < self.retries:
                    time.sleep(self.retry_delay * attempt)
        raise AgentError(
            "%s 调用大模型失败（重试 %d 次）：%s"
            % (self.display_name, self.retries, last_error)
        )
