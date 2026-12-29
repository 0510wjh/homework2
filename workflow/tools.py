"""工具层：优先复用 Homework1 的 read_file_tool。"""
from __future__ import annotations

from pathlib import Path
import sys


def read_source_with_tool(file_path: str) -> str:
    """读取本地源码文件。

    默认复用 Homework1 的 ``read_file_tool``，这样两个作业的 Agent 能力是连贯的；
    如果 Homework1 不在旁边或缺少依赖，则退回等价的标准库实现。
    """
    project_root = Path(__file__).resolve().parent.parent
    homework_root = project_root.parent
    if str(homework_root) not in sys.path:
        sys.path.insert(0, str(homework_root))
    try:
        from code_explain_agent.main import read_file_tool  # type: ignore

        return read_file_tool(file_path)
    except Exception:
        # 不依赖 requests / dotenv 的降级路径，保证 --mock 和单元测试可离线运行。
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
            return f"【文件{file_path}内容】:\n{content}"
        except FileNotFoundError:
            return f"工具错误：文件 {file_path} 找不到，请检查路径"
        except Exception as exc:  # noqa: BLE001
            return f"工具读取异常：{exc}"
