"""Workflow 共享状态。

所有 Agent 通过同一个 WorkflowState 读写：
- artifacts：分析结果、当前文档、审查结果等中间产物
- messages：Agent 之间的消息
- agent_status：每个 Agent 的当前状态
- events：执行日志
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import hashlib

from .core import Message, now_iso


@dataclass
class WorkflowState:
    run_id: str
    input_file: str
    source_code: str
    max_iterations: int = 2
    iteration: int = 0
    mode: str = "real"
    artifacts: Dict[str, Any] = field(default_factory=dict)
    messages: List[Message] = field(default_factory=list)
    agent_status: Dict[str, str] = field(default_factory=dict)
    events: List[Dict[str, Any]] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    status: str = "running"
    started_at: str = field(default_factory=now_iso)
    finished_at: Optional[str] = None
    source_sha256: str = field(init=False)

    def __post_init__(self) -> None:
        self.source_sha256 = hashlib.sha256(self.source_code.encode("utf-8")).hexdigest()

    # ---------------- 消息 ----------------
    def add_message(
        self,
        sender: str,
        recipient: str,
        kind: str,
        payload: Optional[Dict[str, Any]] = None,
        iteration: Optional[int] = None,
    ) -> Message:
        msg = Message(
            sender=sender,
            recipient=recipient,
            kind=kind,
            payload=payload or {},
            iteration=self.iteration if iteration is None else iteration,
        )
        self.messages.append(msg)
        self.log_event(
            "message_sent",
            sender=sender,
            recipient=recipient,
            kind=kind,
            iteration=msg.iteration,
        )
        return msg

    def messages_for(self, recipient: str) -> List[Message]:
        return [m for m in self.messages if m.recipient == recipient]

    # ---------------- 产物 ----------------
    def set_artifact(self, name: str, value: Any) -> Any:
        self.artifacts[name] = value
        return value

    def get_artifact(self, name: str, default: Any = None) -> Any:
        return self.artifacts.get(name, default)

    # ---------------- 状态与日志 ----------------
    def set_status(self, agent: str, status: str) -> None:
        self.agent_status[agent] = status
        self.log_event("agent_status", agent=agent, status=status)

    def log_event(self, event: str, **data: Any) -> None:
        entry: Dict[str, Any] = {"time": now_iso(), "event": event}
        entry.update(data)
        self.events.append(entry)

    def fail(self, error: str) -> None:
        self.errors.append(str(error))
        self.status = "failed"
        self.log_event("workflow_error", error=str(error)[:500])

    # ---------------- 序列化 ----------------
    def to_dict(self) -> Dict[str, Any]:
        """导出状态快照；源码只记录哈希和长度，避免日志过大。"""
        return {
            "run_id": self.run_id,
            "mode": self.mode,
            "status": self.status,
            "input_file": self.input_file,
            "source_chars": len(self.source_code),
            "source_sha256": self.source_sha256,
            "max_iterations": self.max_iterations,
            "iteration": self.iteration,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "agent_status": dict(self.agent_status),
            "errors": list(self.errors),
            "artifacts": self.artifacts,
            "messages": [m.to_dict() for m in self.messages],
            "events": list(self.events),
        }
