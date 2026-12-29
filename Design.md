# Homework2 设计文档：代码文档生成多 Agent Workflow

## 1. 背景与目标

Homework2 要求实现一个 2~3 个 Agent 协作的 Simple Workflow MVP，理解以下核心概念：

- Workflow 编排
- Agent 间通信
- 状态管理
- 顺序流程控制
- 可选的循环、分支、日志和错误处理

本项目选择 PPT 中的 **“文档生成流程（代码 → 分析 → 文档）”** 方向，并增加一个文档审查 Agent 形成闭环：

```text
代码文件 → 代码分析 Agent → 文档编写 Agent → 文档审查 Agent
                                      ▲              │
                                      └── 审查不通过 ─┘
```

选择这个方向的原因：
1. 与 Homework1 的“代码解释 Agent”天然衔接；
2. 可以直接复用作业1的 `read_file_tool` 和 `llm_call`；
3. 流程完整、输入输出清晰，适合展示 Workflow 编排和 Agent 协作；
4. 文档审查提供了条件循环，能体现比纯顺序更完整的流程控制。

---

## 2. 需求对应关系

| PPT 要求 | 本项目实现 |
|---|---|
| 至少 2 个 Agent 协作完成完整流程 | 3 个 Agent：代码分析、文档编写、文档审查 |
| Agent 间消息传递或状态共享 | `Message` 消息 + `WorkflowState.artifacts` 共享产物 |
| 基本流程控制（顺序执行） | `WorkflowEngine` 按 `analyze → write → review` 顺序执行 |
| 推荐：条件分支/循环 | 审查不通过时通过 `router` 回到 `write`，最多 `max_iterations` 轮 |
| 推荐：执行日志与状态追踪 | `events.jsonl`、`messages.jsonl`、`run.log`、`state.json` |
| 推荐：错误处理与恢复 | LLM 调用重试、JSON 解析降级、最大步骤数、最大迭代数、失败状态留痕 |
| 推荐：可视化界面（可选） | 未实现图形界面，使用命令行 + 文本流程图 + 日志 |
| 从项目1复用 | 复用 Homework1 的 `read_file_tool` 与 `llm_call` |
| 文档 | 本文件 + README.md |

---

## 3. 总体架构

![Workflow 示意图](docs/workflow.svg)

```mermaid
flowchart LR
    U[用户 / CLI] --> M[main.py]
    M --> P[pipeline.py 流程组装]
    P --> E[WorkflowEngine]
    E --> S[(WorkflowState 共享状态)]
    E --> A1[CodeAnalystAgent 代码分析]
    E --> A2[DocWriterAgent 文档编写]
    E --> A3[DocReviewerAgent 文档审查]
    A1 --> T[tools.py / Homework1 read_file_tool]
    A1 --> L[LLMClient]
    A2 --> L
    A3 --> L
    L --> LLM[DeepSeek API 或 MockLLM]
    A1 --> S
    A2 --> S
    A3 --> S
    E --> O[outputs: 文档 / 日志 / 状态快照]
```

### 分层说明

| 层 | 文件 | 职责 |
|---|---|---|
| 入口层 | `main.py` | 解析参数、选择真实/Mock 模型、启动流程、打印结果 |
| 流程组装层 | `workflow/pipeline.py` | 创建状态、注册 Agent、配置步骤和审查路由器 |
| 编排层 | `workflow/engine.py` | 顺序调度、条件路由、循环上限、日志落盘 |
| Agent 层 | `workflow/agents.py` | 三个 Agent 的提示词、调用、结果处理 |
| 共享状态层 | `workflow/state.py` | 产物、消息、Agent 状态、事件、错误 |
| 通信/模型层 | `workflow/core.py`、`llm.py`、`mock_llm.py` | 消息结构、基类、LLM 适配、离线 Mock |
| 工具层 | `workflow/tools.py` | 复用 Homework1 的文件读取工具 |

---

## 4. Agent 设计

### 4.1 代码分析 Agent（CodeAnalystAgent）

- **输入**：源码文件路径、工具读取的源码。
- **处理**：
  1. 调用 `read_file_tool` 读取本地文件，记录一次 `tool_call` 事件；
  2. 调用大模型，要求只输出 JSON；
  3. 解析 JSON；如果解析失败，保留原始文本并记录降级事件。
- **输出产物**：`analysis` 字典，包含：
  ```json
  {
    "summary": "代码总体说明",
    "language": "Python",
    "functions": [{"name": "calc_sum", "purpose": "...", "params": [], "returns": "..."}],
    "classes": [],
    "flow": ["步骤1", "步骤2"],
    "key_points": ["关键点"],
    "risks": ["潜在风险"],
    "dependencies": ["依赖"]
  }
  ```
- **发送消息**：`analysis_ready` → `doc_writer`。

### 4.2 文档编写 Agent（DocWriterAgent）

- **输入**：源码、`analysis`、上一轮审查结果和当前草稿（修订时）。
- **处理**：
  1. 用固定章节模板约束文档结构；
  2. 首次生成时只带源码和分析；
  3. 修订时额外带入 `review.issues` 和上一版 `document`，要求输出完整新版；
  4. 如果模型输出为空则报错。
- **输出产物**：`doc_draft` Markdown 字符串。
- **发送消息**：`document_drafted` → `doc_reviewer`。

### 4.3 文档审查 Agent（DocReviewerAgent）

- **输入**：源码、分析、当前草稿。
- **处理**：
  1. 对照源码检查准确性、完整性、可读性；
  2. 输出 JSON：`approved`、`score`、`issues`、`suggestions`；
  3. 规范化 `approved`（兼容 `"true"`/`"false"` 字符串）和分数范围；
  4. 解析失败时默认不通过，防止格式错误被当成“已通过”。
- **输出产物**：`review` 字典。
- **发送消息**：
  - `review_result` → `doc_writer`
  - `review_summary` → `orchestrator`

---

## 5. 流程控制逻辑

### 5.1 顺序执行

流程在 `pipeline.py` 中注册为三个步骤：

```python
engine.add_step("analyze", "code_analyst")
engine.add_step("write", "doc_writer")
engine.add_step("review", "doc_reviewer", router=documentation_router)
```

`WorkflowEngine` 从 `index=0` 开始，按步骤列表执行，每次步骤结束调用对应 Agent，记录 `step_started` / `step_finished` 事件。

### 5.2 条件路由（分支 + 循环）

`documentation_router` 的伪代码：

```python
def documentation_router(state):
    review = state.get_artifact("review") or {}
    if review.get("approved"):
        return None                     # 通过：继续顺序结束
    if state.iteration >= state.max_iterations:
        state.log_event("max_iterations_reached")
        return None                     # 到上限：结束，保留当前版本
    state.iteration += 1
    state.log_event("revision_requested")
    return "write"                      # 不通过：跳回文档编写步骤
```

效果：

```text
analyze → write → review
                 ├─ approved=true  → 结束
                 └─ approved=false → iteration+1 → 回到 write
                                     直到通过或达到 max_iterations
```

### 5.3 防死循环

| 保护 | 位置 | 作用 |
|---|---|---|
| `max_iterations` | `pipeline.py` 路由器 | 限制审查退回次数，默认 2 轮 |
| `max_steps` | `engine.py` | 限制整场 Workflow 执行步数，默认 50 |
| 结构化结果校验 | 审查 Agent | 审查输出格式错误时不会误判为通过 |
| 步骤路由校验 | `engine.py` | `router` 返回不存在的步骤名直接报错 |

---

## 6. 状态与消息设计

### 6.1 共享状态 WorkflowState

```python
@dataclass
class WorkflowState:
    run_id: str
    input_file: str
    source_code: str
    max_iterations: int = 2
    iteration: int = 0
    artifacts: dict          # analysis / doc_draft / review / final_document
    messages: list[Message]  # Agent 间通信记录
    agent_status: dict       # 每个 Agent 的 running/done/failed
    events: list[dict]       # 执行事件日志
    errors: list[str]
    status: str              # running / completed / failed
```

状态是唯一事实来源：Agent 不直接互相调用，而是把结果写入 `artifacts`，再通过 `Message` 通知下游。这样便于：

- 追踪每一步输入输出；
- 中途检查或断点恢复；
- 替换某个 Agent 而不影响其他 Agent。

### 6.2 消息协议

| 字段 | 含义 |
|---|---|
| `sender` | 发送方 Agent |
| `recipient` | 接收方 Agent |
| `kind` | 消息类型，如 `analysis_ready`、`document_drafted`、`review_result` |
| `payload` | 摘要、分数、问题列表等结构化数据 |
| `iteration` | 当前修订轮次 |
| `timestamp` | 发送时间 |

当前消息序列：

```text
code_analyst → doc_writer   : analysis_ready
doc_writer   → doc_reviewer : document_drafted
doc_reviewer → doc_writer   : review_result
doc_reviewer → orchestrator : review_summary
```

---

## 7. 错误处理与可恢复性

1. **输入校验**：输入文件不存在时立即返回错误码 2，不启动流程。
2. **LLM 重试**：`BaseAgent.ask()` 默认重试 2 次；短暂网络失败不会立刻让流程失败。
3. **配置错误**：缺少 API Key 时抛出 `ConfigurationError`，不做无意义重试，并提示配置方式。
4. **JSON 解析降级**：
   - 分析结果解析失败：保留原始文本作为 `summary` 和 `raw_response`，继续流程；
   - 审查结果解析失败：默认 `approved=false`，记录问题，避免静默放行。
5. **流程级失败**：任何未捕获异常都会被引擎捕获，写入 `state.errors` 和日志，状态置为 `failed`，仍保存当前产物。
6. **操作上限**：`max_iterations` 和 `max_steps` 双重限制。

---

## 8. 复用 Homework1

### 8.1 文件读取工具

`workflow/tools.py` 优先：

```python
from code_explain_agent.main import read_file_tool
```

如果 Homework1 不在旁边或依赖缺失，则用等价的本地读取函数兜底，保证 Mock 测试不依赖外部环境。

### 8.2 大模型调用

`workflow/llm.py` 优先：

```python
from code_explain_agent.main import llm_call
```

因此 API Key 读取、模型名（`deepseek-chat`）、接口地址和调用方式都与 Homework1 保持一致。

---

## 9. 扩展性设计

三个扩展点：

1. **新增 Agent**：继承 `BaseAgent`，实现 `run(state)`。
2. **新增步骤**：调用 `engine.register_agent(...)` 和 `engine.add_step(...)`。
3. **新增条件/循环**：给步骤传入 `router(state)`，返回下一步名称或 `None`；`condition(state)` 可以控制步骤是否跳过。

例如扩展到“代码审查流程”只需新增：

```python
class CodeReviewAgent(BaseAgent):
    name = "code_reviewer"
    def run(self, state):
        ...

engine.register_agent(CodeReviewAgent(llm))
engine.add_step("review_code", "code_reviewer", router=...)
```

---

## 10. 测试设计

`tests/test_workflow.py` 使用标准库 `unittest` + `MockLLM`，不依赖网络和真实 API，包含 5 个测试：

1. **顺序执行 + 审查回退闭环**：验证分析/编写/审查执行顺序、消息传递、修订事件和落盘文件。
2. **最大迭代次数**：审查永远不通过时，验证在 `max_iterations` 后停止，不无限循环。
3. **自定义 Agent 扩展**：注册一个新 Agent 作为步骤，验证引擎可扩展。
4. **JSON 解析边界**：验证 Markdown 代码块中的 JSON 能被解析。
5. **输入文件缺失**：验证构造状态时抛出 `FileNotFoundError`。

运行：

```powershell
python -m unittest discover -s tests -v
```

实测：5/5 通过。

---

## 11. 设计取舍与后续改进

### 已实现

- 3 个 Agent 协作完成端到端流程；
- 消息 + 共享状态双通信机制；
- 顺序控制 + 条件循环；
- 执行日志、状态快照、消息记录；
- 错误重试、解析降级、循环保护；
- 复用 Homework1 的工具和 LLM 调用；
- 离线 Mock 与真实 API 两条运行路径。

### 暂未实现

- 并行执行（如同时分析多个文件）；
- 图形化 Workflow 编辑/展示界面；
- 基于 AST 的精确代码语义分析；
- 更细粒度的断点恢复和任务重放。

### 下一步可以这样改进

1. 把步骤配置抽成 JSON/YAML，支持运行时增删 Agent；
2. 前端用 Vue/HTML 展示节点状态和消息流；
3. 加入多文件并行分析，用线程池或异步任务执行；
4. 增加 AST 工具读取函数签名和调用关系，减少模型幻觉；
5. 支持人工审核节点，把“审查 Agent 通过”作为可配置项；
6. 记录每次 LLM 调用的 token 和耗时。

---

## 12. 实测记录

- 离线 Mock：第一次审查 72 分未通过 → 自动修订 → 第二次 92 分通过，共 2 次文档编写、2 次审查；产物在 `demo_output/20261229-091044-sample_code-mock/`。
- 真实 DeepSeek API（输入 Homework1 的 `test_code.py`）：生成 3097 字符文档，审查 93 分通过；产物在 `demo_output/20261229-091101-test_code/`。
- 单元测试：5/5 通过。
