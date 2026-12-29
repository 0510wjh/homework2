"""Homework2：代码文档生成多 Agent Workflow。

核心模块：
- core.py    消息、结果、Agent 基类
- state.py   共享状态
- agents.py  分析 / 文档 / 审查三个 Agent
- engine.py  顺序编排与条件路由
- pipeline.py 组装代码文档生成流程
- llm.py     大模型客户端（复用 Homework1）
- mock_llm.py 离线测试用 Mock
"""
