# handoff-mechanism.md

## 1. Handoff 基础机制

**Handoff 的执行目标：**

Handoff 通过模型可调用的工具接口暴露给 LLM，SDK 根据 Handoff 配置生成对应的工具定义，如果配置了 `input_type`，SDK 使用 Pydantic TypeAdapter 生成结构化参数的 JSON Schema。

**普通 Function Tool 的执行目标：**

将以python对象保存的tool包装成Function Tool ，便于Agent识别理解可调用的tool。

通过交接控制权，切换到对应的Agent负责接下来的执行任务，并将相关任务上下文和完整的消息记录进行交接，便于直接执行下一循环。

## 2. Handoff 注册与构造

**Agent.handoffs：**

声明当前可以交接的Agent。

**handoff() 与 Handoff 对象：**

- handoff() 根据目标 Agent 构造 Handoff 对象。
- Handoff 对象保存目标 Agent 的引用，以及工具定义、回调、历史处理等配置。
- Runner 最终根据 Handoff 对象确定需要切换到的目标 Agent。

**input_type：**

定义结构化任务数据参数，SDK根据它自动生成Handoff需要接受的数据结构JSON Schema。

**get_handoffs()：**

SDK自动将其伪装成一个工具，发给大模型。

## 3. Handoff 执行与 Agent 切换

整个循环中Agent收到处理结果，根据思考和判断决定达到Handoff的触发要求时，发起handoff。

**execute_handoffs()：**

SDK收到调用handoff的请求，识别到并不是调用tool而是进入交接机制，将控制权转交。

**NextStepHandoff：**

execute_handoffs() 完成交接回调及相关历史处理后，返回 `NextStepHandoff(new_agent)`，明确下一步需要执行的目标 Agent。

**Runner 主循环与 current_agent：**

runner识别到NextStepHandoff后，进行更新current_agent，明确控制权交接，所有请求发给当前Agent。

## 4. 结构化任务数据与 Context

**input_type：**

定义结构化任务数据参数。

**Pydantic model参数解析与校验：**

接收到LLM返回的JSON对象的结构化任务数据内容，将其进行校验和解析得到python对象。

**on_handoff：**

SDK 将校验后的结构化 Python 对象传递给开发者定义的回调，由应用代码决定如何处理和保存数据。

**AppContext 与 RunContextWrapper：**

目标Agent 通过RunContextWrapper读取AppContext内容，并使用交接后的模型输入历史继续执行。

**Experiment45 的数据传递过程**

1. 定义 `RefundTask`，包含 `order_id`、`refund_reason` 和 `requested_amount` 三个字段，作为 Handoff 的结构化输入类型。
2. 创建 `AppContext`，其中的 `refund_task` 用于保存当前退款任务数据。
3. 创建 Handoff 时配置 `input_type=RefundTask` 和 `on_handoff=on_refund_handoff`。
4. SDK 根据 `RefundTask` 生成 JSON Schema，模型发起 Handoff 时按照该结构生成参数。
5. SDK 对模型返回的 JSON 参数进行解析和 Pydantic 校验，得到 `RefundTask` Python 对象，再传递给 `on_refund_handoff`。
6. 应用回调通过 `ctx.context.refund_task = input_data`，将校验后的任务数据保存到 AppContext。
7. Refund Specialist 通过 `RunContextWrapper` 访问 AppContext，并从 `refund_task` 中读取任务数据，继续执行退款任务。

**关键结论：**

SDK 负责结构化参数的解析、校验和回调调用；应用代码负责将数据保存到 AppContext。`input_type` 本身不会自动将结构化参数保存到 AppContext，也不会自动将其作为目标 Agent 的主输入。

## 5. Handoff 对话历史管理

**HandoffInputData：**

当配置了 `input_filter` 或启用历史嵌套处理时，SDK 构造 HandoffInputData，将原始输入历史、交接前的运行项、当前回合新产生的运行项及相关 Context 等信息组织起来，供历史处理逻辑使用。

**input_filter：**

在将历史数据内容交给指定的Agent之前，在交接的瞬间，修改或过滤交接给目标 Agent 的聊天记录.

**nest_handoff_history：**

控制是否将前序交接历史整理成嵌套形式，再传递给目标 Agent，改变历史内容的组织与呈现形式。

**默认历史传递行为：**

没有配备input_filter和nest_handoff_history的时候原始输入历史、交接前的运行项和新产生的运行项会直接延续，不需要经过这个容器。

**源码机制与实验验证边界**

- `HandoffInputData` 并不是每次 Handoff 都会创建，只有配置了 `input_filter` 或启用历史嵌套处理时，SDK 才会构造它。
- `input_filter` 接收 `HandoffInputData`，由开发者编写过滤或修改逻辑，并返回处理后的数据。SDK 不会自动识别敏感信息，也不会自动决定删除哪些内容。
- `nest_handoff_history` 通过历史映射逻辑，将前序交接历史整理成嵌套形式，改变历史的组织和呈现方式，不代表自动删除历史、脱敏或压缩 Token。
- `input_filter` 可以通过 `input_items` 指定目标 Agent 使用的模型输入，但这不意味着原始输入历史和完整运行记录也随之删除。
- `execute_handoffs()` 在完成相关历史处理后返回 `NextStepHandoff(new_agent)`，随后由 Runner 执行 Agent 切换。

**实验验证边界：**

Experiment46 验证了 `input_filter` 接收和修改 `HandoffInputData` 的行为，以及 `nest_handoff_history` 启用前后的历史处理差异。实验观察了历史 Mapper 的输出和目标 Agent 的执行表现，但没有使用持久化 Session 单独验证历史在持久化存储中的行为，因此不将实验结论扩大为对 Session 持久化机制的验证。

## 6. 实验记录与验证

- Experiment44：基础 Handoff
  - 实验内容：创建 Triage Agent 和 Refund Specialist，通过 `handoff()` 构造 Handoff，并在 Triage Agent 中配置 `handoffs`。
  - 运行现象：模型发起 Handoff 后，`new_items` 中出现 `HandoffCallItem` 和 `HandoffOutputItem`，最终 `result.last_agent.name` 为 `Refund Specialist`。
  - 关键结论：Handoff 通过模型可调用的工具接口发起，但其执行结果是 Agent 之间的控制权交接，而不是普通 Function Tool 的函数执行。

- Experiment45：结构化输入与 Context
  - 实验内容：使用 `RefundTask` 定义结构化任务数据，通过 `input_type` 和 `on_handoff` 将数据传递给应用 Context。
  - 运行现象：回调接收到经过校验的 `RefundTask` 对象，并通过 `ctx.context.refund_task = input_data` 保存到 AppContext；Refund Specialist 能够通过 `RunContextWrapper` 读取该数据。
  - 关键结论：SDK 负责参数解析、校验和调用回调，应用代码负责保存数据。目标 Agent 可以通过 Context 获取结构化任务数据。

- Experiment46：历史过滤与嵌套
  - 场景 A：使用 `input_filter` 观察 `HandoffInputData`，分别将 `input_items` 设置为 `data.new_items` 和空元组 `()`。
    - 运行现象：过滤函数能够读取原始输入历史和运行项；清空 `input_items` 后，目标 Agent 仍然能够从保留的原始输入历史中识别订单信息，完整的 `new_items` 也仍然存在。
    - 关键结论：`input_items` 与原始输入历史、完整运行记录不是同一个概念。清空 `input_items` 不代表目标 Agent 完全无法接触交接前的原始输入。
  - 场景 B：构建 Triage → Refund → After-sales 的三级 Agent 交接，对比 `nest_handoff_history=False` 和 `True`。
    - 运行现象：关闭嵌套时没有调用历史 Mapper；开启嵌套时，Mapper 接收到前序交接记录，并将其整理成包含 `<CONVERSATION HISTORY>` 的嵌套历史消息。两种模式下，After-sales Specialist 都能够识别前序任务信息。
    - 关键结论：`nest_handoff_history` 改变历史组织形式，不是删除历史或自动压缩上下文。

## 7. 完整执行流程

**从 Triage Agent 到 Refund Specialist 的完整调用链：**

### 1. Handoff 注册

Triage Agent 声明 Handoff，配置目标 Agent 和可选的 `input_type`。

↓

### 2. 工具定义生成

SDK 通过 `get_handoffs()` 将 Handoff 转换为模型可调用的工具定义，并生成相应 Schema。

↓

### 3. 模型发起交接

LLM 根据任务判断是否需要 Handoff，并生成对应的结构化参数。

↓

### 4. SDK 执行交接

`execute_handoffs()` 处理 Handoff 调用，解析并校验参数，调用 `on_handoff`。应用回调自行将数据保存到 AppContext。

↓

### 5. 历史处理

根据配置决定是否使用 `input_filter` 或 `nest_handoff_history` 处理交接历史。

↓

### 6. 返回下一步

SDK 返回 `NextStepHandoff(new_agent)`，明确目标 Agent。

↓

### 7. Runner 切换 Agent

Runner 更新 `current_agent`，继续执行目标 Agent。

**结构化数据通道与对话历史通道的区别：**

- **结构化数据通道：** 传递当前任务状态和业务数据，供应用代码及目标 Agent 使用。
- **对话历史通道：** 保留原始需求和前序交互信息，辅助目标 Agent 理解上下文。