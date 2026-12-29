"""顺序 Workflow 引擎：支持步骤注册、条件路由和循环保护。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
import json

from .core import now_iso
from .state import WorkflowState


@dataclass
class Step:
    """Workflow 中的一个步骤。

    - ``agent_name``：要执行的 Agent
    - ``condition``：可选条件，返回 False 时跳过该步骤
    - ``router``：可选路由器，返回下一步名称可实现分支/循环；返回 None 则顺序执行下一步
    """

    name: str
    agent_name: str
    condition: Optional[Callable[[WorkflowState], bool]] = None
    router: Optional[Callable[[WorkflowState], Optional[str]]] = None


class WorkflowEngine:
    """最小的顺序编排引擎。

    它不绑定具体业务，新增 Agent 只要继承 BaseAgent，再用
    ``register_agent`` + ``add_step`` 注册即可。
    """

    def __init__(
        self,
        state: WorkflowState,
        out_dir: Optional[Path | str] = None,
        max_steps: int = 50,
        verbose: bool = True,
    ) -> None:
        self.state = state
        self.agents: Dict[str, Any] = {}
        self.steps: List[Step] = []
        self.max_steps = max(1, int(max_steps))
        self.verbose = verbose
        project_root = Path(__file__).resolve().parent.parent
        self.out_dir = Path(out_dir) if out_dir else project_root / "outputs"
        self.run_dir: Optional[Path] = None

    # ---------------- 注册 ----------------
    def register_agent(self, agent: Any) -> "WorkflowEngine":
        key = getattr(agent, "name", "")
        if not key:
            raise ValueError("Agent 缺少 name 属性")
        if key in self.agents:
            raise ValueError("Agent 名称重复：%s" % key)
        self.agents[key] = agent
        return self

    def add_step(
        self,
        name: str,
        agent_name: str,
        *,
        condition: Optional[Callable[[WorkflowState], bool]] = None,
        router: Optional[Callable[[WorkflowState], Optional[str]]] = None,
    ) -> "WorkflowEngine":
        if agent_name not in self.agents:
            raise ValueError("步骤 %s 引用了未注册的 Agent：%s" % (name, agent_name))
        if any(step.name == name for step in self.steps):
            raise ValueError("步骤名称重复：%s" % name)
        self.steps.append(Step(name=name, agent_name=agent_name, condition=condition, router=router))
        return self

    # ---------------- 运行 ----------------
    def run(self) -> WorkflowState:
        state = self.state
        state.status = "running"
        state.finished_at = None
        state.log_event(
            "workflow_started",
            steps=[step.name for step in self.steps],
            mode=state.mode,
        )
        if not self.steps:
            state.fail("Workflow 尚未注册任何步骤")
            self._persist()
            return state

        index_by_name = {step.name: i for i, step in enumerate(self.steps)}
        index = 0
        executed = 0
        try:
            self.run_dir = self._make_run_dir()
            while index < len(self.steps):
                if executed >= self.max_steps:
                    raise RuntimeError("超过最大步骤数 %d，可能存在循环" % self.max_steps)
                step = self.steps[index]
                if step.condition is not None and not step.condition(state):
                    state.log_event("step_skipped", step=step.name)
                    index += 1
                    continue

                agent = self.agents[step.agent_name]
                state.log_event(
                    "step_started",
                    step=step.name,
                    agent=agent.name,
                    iteration=state.iteration,
                )
                if self.verbose:
                    print(
                        "\n[步骤 %d] %s（第 %d 轮）"
                        % (executed + 1, agent.display_name, state.iteration)
                    )

                result = agent.run(state)
                executed += 1
                state.log_event(
                    "step_finished",
                    step=step.name,
                    agent=agent.name,
                    status=result.status,
                    summary=result.summary,
                    iteration=state.iteration,
                )
                if self.verbose:
                    print("  ↳ %s" % result.summary)

                if result.status != "done":
                    state.fail(result.error or ("%s 执行失败" % agent.name))
                    break

                next_name = step.router(state) if step.router is not None else None
                if next_name:
                    if next_name not in index_by_name:
                        raise ValueError("路由到了不存在的步骤：%s" % next_name)
                    state.log_event(
                        "step_routed",
                        from_step=step.name,
                        to_step=next_name,
                        iteration=state.iteration,
                    )
                    if self.verbose:
                        print("  ↺ 条件路由：返回步骤 %s 重做" % next_name)
                    index = index_by_name[next_name]
                    continue
                index += 1

            if state.status == "running":
                state.status = "completed"
                state.log_event("workflow_completed", iteration=state.iteration)
        except Exception as exc:  # noqa: BLE001 - 统一记录而不是崩溃退出
            state.fail(str(exc))
        finally:
            state.finished_at = now_iso()
            # 不论成功与否都保存当前最佳文档和最终审查结果
            state.set_artifact("final_document", state.get_artifact("doc_draft", ""))
            state.set_artifact("final_review", state.get_artifact("review", {}))
            self._persist()
        return state

    # ---------------- 落盘 ----------------
    def _make_run_dir(self) -> Path:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        base = self.out_dir / self.state.run_id
        candidate = base
        suffix = 2
        while candidate.exists():
            candidate = self.out_dir / ("%s-%d" % (self.state.run_id, suffix))
            suffix += 1
        candidate.mkdir(parents=True)
        self.state.run_id = candidate.name
        return candidate

    def _persist(self) -> None:
        run_dir = self.run_dir or self._make_run_dir()
        self.run_dir = run_dir
        analysis = self.state.get_artifact("analysis", {})
        review = self.state.get_artifact("review", {})
        document = self.state.get_artifact("doc_draft", "")
        (run_dir / "analysis.json").write_text(
            json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (run_dir / "review.json").write_text(
            json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (run_dir / "document.md").write_text(document, encoding="utf-8")
        (run_dir / "state.json").write_text(
            json.dumps(self.state.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        with (run_dir / "messages.jsonl").open("w", encoding="utf-8") as f:
            for msg in self.state.messages:
                f.write(json.dumps(msg.to_dict(), ensure_ascii=False) + "\n")
        with (run_dir / "events.jsonl").open("w", encoding="utf-8") as f:
            for event in self.state.events:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
        with (run_dir / "run.log").open("w", encoding="utf-8") as f:
            for event in self.state.events:
                name = event.get("event", "")
                time = event.get("time", "")
                extra = " ".join(
                    "%s=%s" % (key, value)
                    for key, value in event.items()
                    if key not in ("time", "event")
                )
                f.write("%s [%s] %s\n" % (time, name, extra))
