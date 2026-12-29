# Homework2：代码文档生成多 Agent Workflow（MVP）

一个可运行的多 Agent 协作示例：输入一个本地代码文件，由 **代码分析 Agent → 文档编写 Agent → 文档审查 Agent** 顺序协作，生成 Markdown 技术文档；如果审查不通过，会自动把意见退回文档编写 Agent 修订，直到通过或达到最大轮次。

本项目复用了 Homework1 的 `read_file_tool` 和 `llm_call`，并在此基础上加入了真正的 Workflow 编排、共享状态、Agent 间消息、条件循环、执行日志和错误处理。

---

## 1. 一分钟看懂

```text
用户输入源码文件
      │
      ▼
┌──────────────────┐    analysis_ready    ┌──────────────────┐
│ 代码分析 Agent    │ ──────────────────▶ │ 文档编写 Agent    │
│ (CodeAnalyst)    │                     │ (DocWriter)      │
└──────────────────┘                     └──────────────────┘
                                                  │
                              document_drafted    │
                                                  ▼
                                         ┌──────────────────┐
                                         │ 文档审查 Agent    │
                                         │ (DocReviewer)    │
                                         └──────────────────┘
                                                  │
                     review_result（不通过）       │
                     ┌────────────────────────────┘
                     ▼
             回到文档编写 Agent 修改
          （最多 max_iterations 轮）
                     │ approved=true
                     ▼
             输出最终文档 + 日志 + 状态快照
```

- **代码分析 Agent**：调用 Homework1 的文件读取工具读取源码，输出结构化分析 JSON（摘要、函数、类、流程、风险等）。
- **文档编写 Agent**：根据源码和分析生成 Markdown 文档；收到审查意见后重写完整新版本。
- **文档审查 Agent**：对照源码和分析检查文档，输出 `approved`、`score`、`issues`、`suggestions`。不通过时由 Workflow 路由器退回编写步骤。
- **Workflow 引擎**：顺序执行、条件路由、循环上限保护、状态/日志持久化。

![Workflow 示意图](docs/workflow.svg)

---

## 2. 目录结构

```text
workflow_mvp/
├── main.py                     # 命令行入口
├── workflow/
│   ├── core.py                 # Message / AgentResult / BaseAgent / 异常
│   ├── state.py                # WorkflowState 共享状态
│   ├── engine.py               # WorkflowEngine 顺序编排与条件路由
│   ├── pipeline.py             # 组装“分析→编写→审查→修订”流程
│   ├── agents.py               # 三个 Agent
│   ├── llm.py                  # LLMClient（复用 Homework1 的 llm_call）
│   ├── mock_llm.py             # 离线测试用 MockLLM
│   └── tools.py                # 复用 Homework1 的 read_file_tool
├── examples/
│   └── sample_code.py          # 演示输入
├── tests/
│   └── test_workflow.py        # 5 个单元测试
├── demo_output/                # Mock 与真实 API 两次运行产生的示例产物
├── docs/
│   └── workflow.svg            # Workflow 流程图
├── requirements.txt
├── .env.example
├── README.md                   # 本文件
└── Design.md                   # 设计说明
```

---

## 3. 环境准备

- Python 3.10+
- 依赖：`requests`、`python-dotenv`

> 如果只拿到 Homework2 的独立压缩包（里面没有 Homework1 目录），请直接看“方式 B”并配置自己的 `.env`；`tools.py` 和 `llm.py` 检测不到 Homework1 时会自动使用项目内的等价实现，Mock 演示不需要 API Key，仍然可以运行。

### 方式 A：直接使用作业1的虚拟环境（推荐）

作业1的 `code_explain_agent/venv` 已经安装了依赖，可以直接用：

```powershell
cd C:\Users\awjdf\OneDrive\Desktop\2412190703吴家豪\workflow_mvp
..\code_explain_agent\venv\Scripts\python.exe main.py examples\sample_code.py --mock
```

### 方式 B：新建虚拟环境

```powershell
cd workflow_mvp
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### 配置 API Key

真实运行需要 `DEEPSEEK_API_KEY`。本项目会自动尝试读取：

1. `workflow_mvp/.env`
2. 作业1的 `code_explain_agent/.env`

也可以手动复制：

```powershell
copy .env.example .env
```

然后在 `.env` 中填写：

```text
DEEPSEEK_API_KEY=你的真实Key
```

> 不要把包含真实 Key 的 `.env` 提交到压缩包或代码仓库。

---

## 4. 运行方式

### 离线 Mock 演示（不需要 Key）

```powershell
python main.py examples/sample_code.py --mock
```

Mock 模式下：
- 不调用外部 API，不消耗 token；
- 第一次文档审查故意返回不通过，用来演示“审查意见 → 退回修订 → 再审通过”的循环；
- 适合课堂演示和单元测试。

### 真实 DeepSeek API 运行

```powershell
python main.py examples/sample_code.py
# 或者复用 Homework1 的测试文件
python main.py ..\code_explain_agent\test_code.py
```

### 常用参数

| 参数 | 说明 | 默认值 |
|---|---|---|
| `input_file` | 要分析的代码文件 | `examples/sample_code.py` |
| `--out-dir` | 输出目录 | `outputs/` |
| `--max-iterations` | 审查不通过时最多修订轮数 | `2` |
| `--mock` | 使用确定性 Mock，不调用真实 API | 关闭 |
| `--quiet` | 不打印过程日志 | 关闭 |

---

## 5. 输出结果

每次运行都会在输出目录下生成独立子目录，例如：

```text
outputs/
└── 20261229-091044-sample_code/
    ├── analysis.json      # 结构化分析结果
    ├── document.md        # 最终 Markdown 文档
    ├── review.json        # 最终审查结果（approved/score/issues）
    ├── state.json         # 完整状态快照（消息、事件、产物、状态）
    ├── messages.jsonl     # Agent 间消息逐行记录
    ├── events.jsonl       # 执行事件逐行记录
    └── run.log            # 人类可读的执行日志
```

终端会显示每一步由哪个 Agent 执行、审查得分，以及是否触发退回修订。

### 本次实测

- **离线 Mock 演示**：第一次审查 72 分未通过 → 自动回到文档编写 Agent → 第二次审查 92 分通过；产物见 `demo_output/20261229-091044-sample_code-mock/`。
- **真实 DeepSeek API 演示**（输入 Homework1 的 `test_code.py`）：生成 3097 字符的 Markdown 文档，审查 93 分通过，最终产物保存在 `demo_output/20261229-091101-test_code/`。

---

## 6. 如何复用 Homework1

`workflow/tools.py` 优先导入：

```python
from code_explain_agent.main import read_file_tool
```

`workflow/llm.py` 优先导入：

```python
from code_explain_agent.main import llm_call
```

这样：
- 文件读取工具与作业1一致；
- 大模型 API 配置、模型和调用方式与作业1一致；
- 如果作业1不在旁边，代码会自动退回本项目内的等价实现和内部 LLM 调用，仍然可以单独运行。

---

## 7. Agent 间如何通信

每个 Agent 不直接调用下一个 Agent，而是：

1. 把自己的产物写入共享的 `WorkflowState.artifacts`；
2. 发送一条 `Message`，例如 `analysis_ready`、`document_drafted`、`review_result`；
3. 由 `WorkflowEngine` 根据步骤和路由器决定下一步执行谁。

消息字段：

```json
{
  "sender": "doc_reviewer",
  "recipient": "doc_writer",
  "kind": "review_result",
  "payload": {
    "approved": false,
    "score": 72,
    "issues": ["缺少对边界情况的说明"]
  },
  "iteration": 0
}
```

流程控制：
- 默认顺序执行 `analyze → write → review`；
- `review` 步骤注册了路由器：`approved=false` 且未到最大轮次时返回 `write`，形成条件循环；
- 达到 `max_iterations` 后结束，保留当前最佳文档并在日志中记录 `max_iterations_reached`；
- 引擎还有 `max_steps` 上限，防止配置错误导致死循环。

---

## 8. 测试

```powershell
python -m unittest discover -s tests -v
```

当前 5 个测试全部通过，覆盖：
- 三个 Agent 的顺序执行；
- Agent 间消息和共享状态；
- 审查不通过后的自动修订循环；
- 达到最大迭代次数后的停止；
- 注册自定义 Agent 的扩展能力；
- 缺失输入文件和 JSON 解析边界。

---

## 9. 如何扩展

新增一个 Agent：

1. 继承 `workflow.core.BaseAgent`，实现 `run(state)`；
2. 在 `pipeline.py` 中 `engine.register_agent(MyAgent(llm))`；
3. 用 `engine.add_step("step_name", "my_agent")` 加入流程；
4. 如果需要分支/循环，给步骤传一个 `router(state)` 函数，返回下一步名称或 `None`。

这套结构可以很方便地扩展成“需求 → 设计 → 编码 → 测试”等其他流程。

---

## 10. 已知限制

- 当前是 **顺序流程 + 条件循环**，没有实现并行执行；
- 没有可视化界面（PPT 中为可选推荐项），使用命令行和日志展示流程；
- 文档分析面向文本代码，不解析 AST 语义；
- 真实模型输出可能格式不稳定：分析/审查 JSON 解析失败时会记录降级结果，不会让程序直接崩溃；
- 测试覆盖的是工作流和 Mock 协作逻辑，真实 API 生成质量受模型影响。

更详细的设计、数据结构、流程图和需求对应关系见 [Design.md](Design.md)。

---

## 11. 一分钟演示视频脚本（可选）

1. 打开终端：`cd workflow_mvp`
2. 运行 `python main.py examples\sample_code.py --mock`，指出三个 Agent 依次出现。
3. 指出第一次文档审查“未通过 72 分”，Workflow 自动回到文档编写 Agent，第二次“通过 92 分”。
4. 打开 `demo_output\20261229-091044-sample_code-mock\`，展示 `document.md`、`messages.jsonl`、`run.log`。
5. 打开 `demo_output\20261229-091101-test_code\document.md`，展示真实 DeepSeek API 生成的完整文档。
6. 运行 `python -m unittest discover -s tests -v`，展示 5 个测试通过。
7. 用一句话总结：输入代码文件，三个 Agent 顺序协作，审查不通过就自动退回修订，所有中间产物和消息都有日志可查。
