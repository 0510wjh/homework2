"""三个协作 Agent：代码分析、文档编写、文档审查。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional
import json
import re

from .core import AgentError, AgentResult, BaseAgent
from .state import WorkflowState
from .tools import read_source_with_tool


def _clip(text: str, limit: int = 14000) -> str:
    text = str(text or "")
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...[内容过长，已截断]..."


def parse_json_response(text: str) -> Optional[Dict[str, Any]]:
    """从模型回复中提取 JSON 对象，兼容 Markdown 代码块。"""
    if not text:
        return None
    raw = text.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\s*```$", "", raw)
    candidates = [raw]
    start, end = raw.find("{"), raw.rfind("}")
    if start != -1 and end > start:
        candidates.append(raw[start : end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except (ValueError, TypeError):
            continue
        if isinstance(value, dict):
            return value
    return None


class CodeAnalystAgent(BaseAgent):
    """阅读源码，产出结构化分析结果。"""

    name = "code_analyst"
    display_name = "代码分析 Agent"
    system_prompt = (
        "你是代码分析 Agent，负责阅读源码并产出可核验的结构化分析。"
        "只输出一个 JSON 对象，不要 Markdown 代码块，不要额外解释。"
        "JSON 字段必须包含：summary(string)、language(string)、"
        "functions(list of {name, purpose, params, returns})、classes(list)、"
        "flow(list of strings)、key_points(list of strings)、risks(list of strings)、"
        "dependencies(list of strings)。不得编造源码中不存在的函数或类。"
    )

    def run(self, state: WorkflowState) -> AgentResult:
        state.set_status(self.name, "running")
        state.log_event("agent_started", agent=self.name)
        tool_text = read_source_with_tool(state.input_file)
        state.log_event(
            "tool_call", agent=self.name, tool="read_file_tool", path=state.input_file
        )
        if "工具错误" in tool_text or "工具读取异常" in tool_text:
            raise AgentError(tool_text)

        prompt = f"""【任务：代码分析】
请分析下面的本地源码，并按系统要求输出 JSON。

文件路径：{state.input_file}
工具读取结果：
{tool_text}
"""
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": _clip(prompt, 16000)},
        ]
        raw = self.ask(state, messages)
        analysis = parse_json_response(raw)
        if not isinstance(analysis, dict):
            state.log_event("analysis_parse_fallback", agent=self.name)
            analysis = {
                "summary": _clip(raw, 1200),
                "language": "unknown",
                "functions": [],
                "classes": [],
                "flow": [],
                "key_points": [],
                "risks": ["模型输出不是合法 JSON，已保留原始分析文本"],
                "dependencies": [],
                "raw_response": raw,
            }

        # 保证下游能安全读取这些键
        for key, default in (
            ("functions", []),
            ("classes", []),
            ("flow", []),
            ("key_points", []),
            ("risks", []),
            ("dependencies", []),
        ):
            analysis.setdefault(key, default)

        state.set_artifact("analysis", analysis)
        state.set_artifact("analysis_raw", raw)
        state.add_message(
            self.name,
            "doc_writer",
            "analysis_ready",
            {
                "summary": str(analysis.get("summary", ""))[:500],
                "function_count": len(analysis.get("functions") or []),
            },
        )
        state.set_status(self.name, "done")
        return AgentResult(
            agent=self.name,
            status="done",
            summary="完成代码分析：%d 个函数，%d 个类"
            % (len(analysis.get("functions") or []), len(analysis.get("classes") or [])),
        )


class DocWriterAgent(BaseAgent):
    """根据分析结果生成技术文档；收到审查意见后进行修订。"""

    name = "doc_writer"
    display_name = "文档编写 Agent"
    system_prompt = (
        "你是技术文档 Agent。根据代码和结构化分析，编写面向开发者的 Markdown 文档。"
        "必须包含以下二级标题：## 1. 代码概述、## 2. 功能与调用关系、"
        "## 3. 核心逻辑说明、## 4. 输入输出与边界情况、"
        "## 5. 运行方式与示例、## 6. 潜在问题与改进建议。"
        "只输出 Markdown 正文，不要额外解释，不得编造代码中不存在的功能。"
    )

    def run(self, state: WorkflowState) -> AgentResult:
        state.set_status(self.name, "running")
        state.log_event("agent_started", agent=self.name, iteration=state.iteration)
        analysis = state.get_artifact("analysis") or {}
        review = state.get_artifact("review") or {}
        previous = state.get_artifact("doc_draft") or ""

        prompt = f"""【任务：文档编写】
迭代轮次：{state.iteration}
文件路径：{state.input_file}

源码：
```python
{_clip(state.source_code, 14000)}
```

结构化分析（JSON）：
{_clip(json.dumps(analysis, ensure_ascii=False, indent=2), 10000)}
"""
        if state.iteration > 0 and review and not review.get("approved", False):
            prompt += f"""
上一轮审查结果：
{json.dumps(review, ensure_ascii=False, indent=2)}

当前文档：
{_clip(previous, 12000)}

请逐条回应审查意见，修复问题后输出完整的新版 Markdown 文档。
"""

        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": _clip(prompt, 20000)},
        ]
        raw = self.ask(state, messages)
        document = (raw or "").strip()
        if not document:
            raise AgentError("文档编写 Agent 返回空内容")
        if not document.startswith("#"):
            document = "# 代码文档\n\n" + document

        state.set_artifact("doc_draft", document)
        state.add_message(
            self.name,
            "doc_reviewer",
            "document_drafted",
            {"chars": len(document), "iteration": state.iteration},
        )
        state.set_status(self.name, "done")
        return AgentResult(
            agent=self.name,
            status="done",
            summary="生成文档 %d 字符" % len(document),
        )


class DocReviewerAgent(BaseAgent):
    """对照源码和分析审查文档，决定是否通过或退回修订。"""

    name = "doc_reviewer"
    display_name = "文档审查 Agent"
    system_prompt = (
        "你是文档审查 Agent。对照源码和结构化分析，检查文档是否准确、完整、清晰。"
        "只输出一个 JSON 对象，不要 Markdown 代码块："
        '{"approved": true 或 false, "score": 0-100, '
        '"issues": ["问题..."], "suggestions": ["建议..."]}。'
        "如果文档缺少必要章节、与源码不一致、编造了不存在的功能或缺少运行示例，"
        "应输出 approved=false。"
    )

    def run(self, state: WorkflowState) -> AgentResult:
        state.set_status(self.name, "running")
        state.log_event("agent_started", agent=self.name, iteration=state.iteration)
        document = state.get_artifact("doc_draft") or ""
        analysis = state.get_artifact("analysis") or {}
        prompt = f"""【任务：文档审查】
迭代轮次：{state.iteration}

源码：
```python
{_clip(state.source_code, 12000)}
```

结构化分析：
{_clip(json.dumps(analysis, ensure_ascii=False, indent=2), 8000)}

待审查文档：
{_clip(document, 14000)}

请判断文档是否可以交付，并给出 0-100 分和具体问题。
"""
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": _clip(prompt, 20000)},
        ]
        raw = self.ask(state, messages)
        review = parse_json_response(raw)
        if not isinstance(review, dict):
            state.log_event("review_parse_fallback", agent=self.name)
            review = {
                "approved": False,
                "score": 0,
                "issues": ["审查输出不是合法 JSON，无法自动判定通过"],
                "suggestions": ["请重新审查文档"],
                "raw_response": raw,
            }

        approved = review.get("approved")
        if isinstance(approved, str):
            approved = approved.strip().lower() in ("true", "yes", "1", "approved", "pass")
        review["approved"] = bool(approved)
        try:
            score = int(float(review.get("score", 0)))
        except (TypeError, ValueError):
            score = 0
        review["score"] = max(0, min(100, score))
        for key in ("issues", "suggestions"):
            value = review.get(key) or []
            if isinstance(value, str):
                value = [value]
            review[key] = [str(item) for item in value]

        state.set_artifact("review", review)
        state.add_message(
            self.name,
            "doc_writer",
            "review_result",
            {
                "approved": review["approved"],
                "score": review["score"],
                "issues": review["issues"],
            },
        )
        state.add_message(
            self.name,
            "orchestrator",
            "review_summary",
            {"approved": review["approved"], "score": review["score"]},
        )
        state.set_status(self.name, "done")
        return AgentResult(
            agent=self.name,
            status="done",
            summary="审查%s，得分 %d"
            % ("通过" if review["approved"] else "未通过", review["score"]),
        )
