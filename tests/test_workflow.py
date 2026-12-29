"""Homework2 核心测试：消息、状态共享、顺序执行、条件循环、扩展性。

不调用真实大模型，使用 MockLLM 可在任意环境离线运行。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from workflow.agents import parse_json_response  # noqa: E402
from workflow.core import AgentResult, BaseAgent  # noqa: E402
from workflow.engine import WorkflowEngine  # noqa: E402
from workflow.mock_llm import MockLLM  # noqa: E402
from workflow.pipeline import build_documentation_engine, build_state  # noqa: E402


class WorkflowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.input_path = self.root / "sample.py"
        self.input_path.write_text(
            "def add(a, b):\n    return a + b\n\n\ndef mul(a, b):\n    return a * b\n",
            encoding="utf-8",
        )
        self.out_dir = self.root / "outputs"

    def run_workflow(self, reject_first_n=1, max_iterations=2):
        llm = MockLLM(reject_first_n=reject_first_n)
        state = build_state(
            self.input_path, max_iterations=max_iterations, mode="mock"
        )
        engine = build_documentation_engine(
            state, llm, out_dir=self.out_dir, verbose=False
        )
        engine.run()
        return state, llm, engine

    def test_sequential_pipeline_with_review_loop(self) -> None:
        state, llm, engine = self.run_workflow(reject_first_n=1, max_iterations=2)

        self.assertEqual(state.status, "completed")
        self.assertEqual(state.agent_status["code_analyst"], "done")
        self.assertEqual(state.agent_status["doc_writer"], "done")
        self.assertEqual(state.agent_status["doc_reviewer"], "done")
        # 分析 1 次；第一次审查不通过后，文档编写和审查各再执行 1 次
        self.assertEqual(llm.calls["analysis"], 1)
        self.assertEqual(llm.calls["write"], 2)
        self.assertEqual(llm.calls["review"], 2)
        self.assertEqual(state.iteration, 1)
        self.assertTrue(state.get_artifact("review")["approved"])

        # 消息传递：分析 → 编写 → 审查 → 反馈
        pairs = [(m.sender, m.recipient, m.kind) for m in state.messages]
        self.assertIn(("code_analyst", "doc_writer", "analysis_ready"), pairs)
        self.assertIn(("doc_writer", "doc_reviewer", "document_drafted"), pairs)
        self.assertIn(("doc_reviewer", "doc_writer", "review_result"), pairs)
        self.assertIn(("doc_reviewer", "orchestrator", "review_summary"), pairs)

        # 事件顺序：分析 → 编写 → 审查 → 路由回写 → 再审查
        started = [
            e["step"]
            for e in state.events
            if e.get("event") == "step_started"
        ]
        self.assertEqual(started, ["analyze", "write", "review", "write", "review"])
        self.assertTrue(
            any(e.get("event") == "revision_requested" for e in state.events)
        )

        # 落盘产物
        run_dir = engine.run_dir
        self.assertIsNotNone(run_dir)
        for name in (
            "analysis.json",
            "document.md",
            "review.json",
            "state.json",
            "messages.jsonl",
            "events.jsonl",
            "run.log",
        ):
            self.assertTrue((run_dir / name).is_file(), name)
        doc = (run_dir / "document.md").read_text(encoding="utf-8")
        self.assertIn("# 代码文档", doc)
        self.assertIn("## 1. 代码概述", doc)

    def test_stops_at_max_iterations(self) -> None:
        # reject_first_n=None 表示审查永远不通过
        state, llm, _ = self.run_workflow(reject_first_n=None, max_iterations=1)

        self.assertEqual(state.status, "completed")
        self.assertEqual(state.iteration, 1)
        self.assertEqual(llm.calls["write"], 2)
        self.assertEqual(llm.calls["review"], 2)
        self.assertFalse(state.get_artifact("review")["approved"])
        self.assertTrue(
            any(e.get("event") == "max_iterations_reached" for e in state.events)
        )

    def test_custom_agent_extension(self) -> None:
        """证明架构可扩展：注册一个自定义 Agent 即可成为新步骤。"""

        class EchoAgent(BaseAgent):
            name = "echo"
            display_name = "Echo Agent"

            def run(self, state):
                state.set_artifact("echo", "hello")
                state.set_status(self.name, "done")
                return AgentResult(agent=self.name, status="done", summary="echo")

        state = build_state(self.input_path, max_iterations=0, mode="mock")
        engine = WorkflowEngine(state, out_dir=self.out_dir, verbose=False)
        engine.register_agent(EchoAgent(llm=None))
        engine.add_step("echo", "echo")
        engine.run()
        self.assertEqual(state.status, "completed")
        self.assertEqual(state.artifacts["echo"], "hello")
        self.assertIn("echo", state.agent_status)

    def test_parse_json_from_code_fence(self) -> None:
        parsed = parse_json_response('```json\n{"approved": true, "score": 90}\n```')
        self.assertEqual(parsed, {"approved": True, "score": 90})

        with tempfile.TemporaryDirectory() as d:
            state = build_state(self.input_path, mode="mock")
            self.assertTrue(state.source_sha256)
            self.assertEqual(state.input_file, str(self.input_path.resolve()))

    def test_missing_input_file_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            build_state(self.root / "not_exists.py", mode="mock")


if __name__ == "__main__":
    unittest.main()
