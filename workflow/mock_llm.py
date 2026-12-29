"""离线 Mock LLM：用于单元测试和无 API Key 的演示。"""
from __future__ import annotations

from typing import Any, Dict, List
import json
import re


class MockLLM:
    """按提示词中的任务标记返回确定性结果。

    ``reject_first_n`` 控制前几次文档审查返回未通过，方便演示修复循环：
    - 1：第一次不通过，第二次通过
    - None：永远不通过（用于测试最大迭代次数）
    """

    def __init__(self, reject_first_n: int | None = 1) -> None:
        self.reject_first_n = reject_first_n
        self.calls: Dict[str, int] = {"analysis": 0, "write": 0, "review": 0}

    def chat(self, messages: List[Dict[str, str]], **kwargs: Any) -> str:
        text = "\n".join(str(m.get("content", "")) for m in messages)
        if "【任务：代码分析】" in text:
            self.calls["analysis"] += 1
            functions = re.findall(r"def\s+(\w+)\s*\(", text)
            classes = re.findall(r"class\s+(\w+)", text)
            unique_functions = list(dict.fromkeys(functions))
            unique_classes = list(dict.fromkeys(classes))
            analysis = {
                "summary": "示例代码包含若干函数和一个类，核心是围绕输入数据完成计算或状态处理。",
                "language": "Python",
                "functions": [
                    {"name": name, "purpose": "示例函数", "params": [], "returns": "见源码"}
                    for name in unique_functions
                ],
                "classes": unique_classes,
                "flow": ["读取源码", "按函数和类组织逻辑", "返回计算结果"],
                "key_points": ["包含函数定义，便于逐段分析", "存在边界输入时需要额外校验"],
                "risks": ["示例代码可能缺少异常处理", "输入类型和取值范围未做严格校验"],
                "dependencies": ["标准库"],
            }
            return json.dumps(analysis, ensure_ascii=False)

        if "【任务：文档审查】" in text:
            self.calls["review"] += 1
            if self.reject_first_n is None or self.calls["review"] <= self.reject_first_n:
                return json.dumps(
                    {
                        "approved": False,
                        "score": 72,
                        "issues": ["缺少对边界情况的说明", "运行示例不够完整"],
                        "suggestions": ["补充异常输入说明", "补充可直接运行的命令示例"],
                    },
                    ensure_ascii=False,
                )
            return json.dumps(
                {
                    "approved": True,
                    "score": 92,
                    "issues": [],
                    "suggestions": ["可以补充更多调用示例"],
                },
                ensure_ascii=False,
            )

        self.calls["write"] += 1
        functions = list(dict.fromkeys(re.findall(r"def\s+(\w+)\s*\(", text)))
        func_text = "\n".join(f"- `{name}()`：示例函数，详见源码。" for name in functions) or "- 请参考源码。"
        return f"""# 代码文档

## 1. 代码概述

本文档由代码分析结果生成，用于说明示例代码的结构、功能和处理逻辑。

## 2. 功能与调用关系

{func_text}

## 3. 核心逻辑说明

代码先读取输入，再按函数或类中的处理逻辑执行，最终返回结果。

## 4. 输入输出与边界情况

- 输入：函数参数或类初始化参数。
- 输出：计算或处理后的结果。
- 边界：空输入、非法类型或越界数据需要额外校验。

## 5. 运行方式与示例

```bash
python examples/sample_code.py
```

## 6. 潜在问题与改进建议

- 补充异常处理。
- 补充更完整的测试用例。
"""
