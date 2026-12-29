"""Homework2 入口：代码文档生成 Workflow MVP。

用法：
    python main.py examples/sample_code.py --mock     # 离线演示
    python main.py ..\\code_explain_agent\\test_code.py  # 调用真实 DeepSeek API
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from workflow.mock_llm import MockLLM  # noqa: E402
from workflow.pipeline import build_documentation_engine, build_state  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="代码文档生成多 Agent Workflow（Homework2）"
    )
    parser.add_argument(
        "input_file",
        nargs="?",
        default=str(PROJECT_ROOT / "examples" / "sample_code.py"),
        help="要分析的本地代码文件（默认：examples/sample_code.py）",
    )
    parser.add_argument(
        "--out-dir",
        default=str(PROJECT_ROOT / "outputs"),
        help="输出目录（每次运行会在其下创建独立 run 子目录）",
    )
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=2,
        help="文档审查未通过时最多修订几轮（默认 2）",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="使用确定性 Mock LLM，不调用外部 API，也不消耗 token",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="不打印每一步的执行过程，只打印最终结果",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    input_file = Path(args.input_file).expanduser()
    if not input_file.is_absolute():
        input_file = Path.cwd() / input_file

    try:
        state = build_state(
            input_file,
            max_iterations=args.max_iterations,
            mode="mock" if args.mock else "real",
        )
    except FileNotFoundError as exc:
        print("错误：%s" % exc, file=sys.stderr)
        return 2

    if args.mock:
        llm = MockLLM()
        mode_text = "离线 Mock（不调用真实 API）"
    else:
        from workflow.llm import LLMClient

        llm = LLMClient()
        if not os.getenv("DEEPSEEK_API_KEY"):
            print(
                "错误：未找到 DEEPSEEK_API_KEY。请复制 .env.example 为 .env 并填写 Key，"
                "或保留 Homework1 的 code_explain_agent/.env。",
                file=sys.stderr,
            )
            return 2
        mode_text = "真实 DeepSeek API"

    print("=" * 64)
    print("Homework2 · 代码文档生成 Workflow")
    print("输入文件：%s" % state.input_file)
    print("运行模式：%s" % mode_text)
    print("=" * 64)

    engine = build_documentation_engine(
        state,
        llm,
        out_dir=args.out_dir,
        verbose=not args.quiet,
    )
    state = engine.run()

    review = state.get_artifact("review") or {}
    print("\n" + "=" * 64)
    print("流程状态：%s" % state.status)
    print(
        "文档审查：%s（得分 %s）"
        % ("通过" if review.get("approved") else "未通过", review.get("score", "-"))
    )
    print("修订轮次：%d / %d" % (state.iteration, state.max_iterations))
    print("Agent 状态：%s" % state.agent_status)
    print("消息数量：%d" % len(state.messages))
    print("输出目录：%s" % (engine.run_dir or "(未生成)"))
    if engine.run_dir:
        print("最终文档：%s" % (engine.run_dir / "document.md"))
        print("执行日志：%s" % (engine.run_dir / "run.log"))
    if state.errors:
        print("错误信息：%s" % "；".join(state.errors))
    print("=" * 64)
    return 0 if state.status == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
