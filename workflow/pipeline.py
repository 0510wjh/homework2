"""把三个 Agent 组装成「代码 → 分析 → 文档 → 审查 → 修订」流程。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional
import re
import time

from .agents import CodeAnalystAgent, DocReviewerAgent, DocWriterAgent
from .engine import WorkflowEngine
from .state import WorkflowState


def _safe_stem(path: Path) -> str:
    stem = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", path.stem).strip("_")
    return stem[:40] or "code"


def build_state(
    input_file: str | Path,
    *,
    max_iterations: int = 2,
    mode: str = "real",
) -> WorkflowState:
    """读取源码并创建一次 Workflow 的共享状态。"""
    path = Path(input_file).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError("找不到源码文件：%s" % path)
    source = path.read_text(encoding="utf-8", errors="replace")
    run_id = "%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), _safe_stem(path))
    return WorkflowState(
        run_id=run_id,
        input_file=str(path),
        source_code=source,
        max_iterations=max(0, int(max_iterations)),
        mode=mode,
    )


def documentation_router(state: WorkflowState) -> Optional[str]:
    """文档审查后的条件分支：不通过且未到上限时回到 write。"""
    review = state.get_artifact("review") or {}
    if review.get("approved"):
        state.log_event("review_approved", iteration=state.iteration)
        return None
    if state.iteration >= state.max_iterations:
        state.log_event(
            "max_iterations_reached",
            iteration=state.iteration,
            issues=review.get("issues", []),
        )
        return None
    state.iteration += 1
    state.log_event(
        "revision_requested",
        iteration=state.iteration,
        issues=review.get("issues", []),
    )
    return "write"


def build_documentation_engine(
    state: WorkflowState,
    llm: Any,
    *,
    out_dir: Optional[Path | str] = None,
    verbose: bool = True,
) -> WorkflowEngine:
    """创建并注册三个 Agent 的代码文档生成流水线。"""
    engine = WorkflowEngine(state, out_dir=out_dir, verbose=verbose)
    engine.register_agent(CodeAnalystAgent(llm))
    engine.register_agent(DocWriterAgent(llm))
    engine.register_agent(DocReviewerAgent(llm))
    engine.add_step("analyze", "code_analyst")
    engine.add_step("write", "doc_writer")
    engine.add_step("review", "doc_reviewer", router=documentation_router)
    return engine
