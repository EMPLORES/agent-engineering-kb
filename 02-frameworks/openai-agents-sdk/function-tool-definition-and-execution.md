# OpenAI Agents SDK：Function Tool 定义与执行机制

## 1. 实验目标与环境

记录：

- 本次研究要解决的问题：OpenAI Agents SDK 的真实 Function Tool 的定义、参数 Schema 生成和本地函数执行
- `openai-agents` 版本：`0.26.2`。
- 使用的模型和兼容接口：模型为：DeepSeek v4.1 flash，兼容接口为：阿里云百炼提供的 OpenAI 兼容 Chat Completions 接口
- Experiment43 使用真实的 OpenAI Agents SDK，将本地 Python 订单查询函数包装为 Function Tool，验证工具 Schema 自动生成、Agent 注册、模型发起工具调用、本地函数执行以及执行结果返回的完整过程。

本实验仅研究基础 Function Tool，不涉及 Hosted Tools、MCP、Tool Guardrail 等扩展机制

- 实验使用的本地订单查询函数。

## 2. Function Tool：定义与包装

重点记录：

- Function Tool 是 OpenAI Agents SDK 提供的一种工具类型，能够将本地 Python 函数包装成模型可以识别和请求调用的工具。

- `@function_tool` 的作用：将 Python 函数包装为 SDK 的 FunctionTool，并根据函数签名、类型注解、默认值和 Docstring 等信息构建工具定义及参数 Schema。

装饰器通过读取当前python对象的tool的信息包括其类别然后将其包装成functiontool，然后自动生成schema定义的数据类型及格式

- `@function_tool`：使用默认配置包装函数。
- `@function_tool(...)`：允许传入配置参数，例如自定义工具名称、描述、严格 Schema 模式等，再完成包装。

## 3. Function Schema：自动生成机制

这是本次研究的重要部分。

记录 SDK 如何从 Python 函数提取信息：在functiontool进行包装的时候，通过以python对象表示的tool的各种信息以及数据类型等提取信息

| Python 函数信息 | Schema 中的用途 |
|---|---|
| 函数名称 | Tool name |
| Docstring | Tool description |
| 参数名称 | Schema properties |
| 类型注解 | 参数类型 |
| 默认值 | 判断参数是否必需 |
| Args 文档 | 参数 description |

进一步记录源码研究结论：

- `_build_function_schema()` 的职责：根据 Python 函数的签名、类型注解、默认值和文档信息，构建 Function Tool 的参数定义，并生成对应的 Pydantic Model 和 JSON Schema，最终形成 FuncSchema。

通过解析函数签名和类型以及注解通过 `create_model()` 动态创建 Pydantic 模型

将之前整理好的参数字段交给Pydantic Model，然后通过 `model_json_schema()` 生成 JSON Schema

- `required` 的判断依据：该参数是否有默认值，没有默认值则为必要字段

## 4. Agent：Tool 注册

记录：

- Agent.tools 用于配置 Agent 可使用的工具，使 SDK 能够在向模型发送请求时提供对应的工具定义，并在执行流程中识别这些工具

- 如何将 FunctionTool 注册给 Agent：结合Function Tool包装好的tool，和pydantic model自动生成的schema注册成Agent.tools

- 注册和执行的区别：注册只是让Agent拥有整个工具的使用权限和定义，而执行是通过runner接收Agent提出的调用请求进行工具调用

- 为什么装饰函数本身不会自动执行：装饰函数本身仅将python对象的tool包装成Agent能够理解的FunctionTool

## 5. Function Tool：参数解析与执行机制

这是第二个核心部分。

### 完整执行流程

```mermaid
flowchart TD
    A["模型返回 Tool Call"] --> B["JSON 参数字符串"]

    B --> C["_parse_function_tool_json_input()<br/>将 JSON 字符串解析为 Python 对象，并检查基本结构是否为字典"]

    C --> D["_prepare_arguments()<br/>调用 JSON 解析函数，使用 Pydantic Model 校验参数，再通过 schema.to_call_args() 转换成函数调用所需的 args 和 kwargs"]

    D --> E["Pydantic Model 校验"]
    E --> F["schema.to_call_args()"]

    F --> G["_on_invoke_tool_impl()<br/>调用参数准备流程，根据同步或异步函数类型执行本地函数，并处理返回值"]

    G --> H{"函数类型"}

    H -->|同步函数| I["asyncio.to_thread()"]
    H -->|异步函数| J["await"]

    I --> K["本地 Python 函数执行"]
    J --> K

    K --> L["_validate_function_tool_output()<br/>校验函数返回值是否符合预期的输出要求"]

    L --> M["工具执行结果"]

    style A fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style B fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style C fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style D fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style E fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style F fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style G fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style H fill:#fff3d9,stroke:#e6c77a,color:#222
    style I fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style J fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style K fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style L fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style M fill:#e8f1fc,stroke:#c5d8f0,color:#222
```

### 需要说明各函数的职责

- `_parse_function_tool_json_input()`：将JSON字符串解析成python字典

- `_prepare_arguments()`：将JSON字符串解析成python字典，将解析后的python字典交给pydantic model进行校验，返回经过准备的参数结构，其中包含转换后的 args 和 kwargs。

- `_on_invoke_tool_impl()`：接收到SDK给出的安全python对象后真正执行，根据函数类型执行异步函数或同步函数

- `_validate_function_tool_output()`：对执行本地函数返回值进行校验，最后返回结果

注意：这里记录我们实际查看过的源码机制，不需要把 SDK 全部内部实现都抄进知识库。

## 6. Tool 执行结果与 RunResult

结合 Experiment43 的真实运行结果记录：

- `ToolCallItem`：模型发出的工具调用请求。
- `ToolCallOutputItem`：工具执行后的结果。
- `MessageOutputItem`：模型接收到工具结果后生成的消息。
- 工具结果如何进入后续模型交互。
- 最终结果如何体现在 `RunResult` 中。

## 7. 完整执行流程

### 一、工具定义阶段

```mermaid
flowchart TD
    A["Python函数定义<br/>函数签名 + 类型注解 + Docstring"]
    B["_build_function_schema()<br/>读取函数信息，构建字段定义"]
    C["create_model()<br/>动态创建 Pydantic Model"]
    D["model_json_schema()<br/>生成 JSON Schema"]
    E["FuncSchema<br/>保存名称、描述、参数模型、JSON Schema、函数签名等信息"]
    F["FunctionTool<br/>完成工具包装"]

    A --> B --> C --> D --> E --> F

    style A fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style B fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style C fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style D fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style E fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style F fill:#e8f1fc,stroke:#c5d8f0,color:#222
```

### 二、工具注册阶段

```mermaid
flowchart TD
    A["FunctionTool<br/>包装后的工具"]
    B["Agent.tools()<br/>完成工具注册，将包装后的 FunctionTool 注册给 Agent，让 Agent 拥有这个工具的使用权限和定义"]

    A --> B

    style A fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style B fill:#e8f1fc,stroke:#c5d8f0,color:#222
```

### 三、工具执行阶段

```mermaid
flowchart TD
    A["模型提出调用tool请求"]
    B["Runner接收并调度"]
    C["prepare_arguments()<br/>解析模型返回的JSON字符串，返回python字典，将python字典交给Pydantic Model进行校验，返回经过准备的参数结构，其中包含转换后的 args 和 kwargs。"]
    D["on_invoke_tool_impl()<br/>根据本地函数类型选择执行同步函数或异步函数"]
    E{"函数类型"}
    F["同步函数<br/>asyncio.to_thread()"]
    G["异步函数<br/>await"]
    H["本地 Python 函数执行"]
    I["validate_function_tool_output()<br/>执行完会对返回值进行校验"]

    A --> B --> C --> D --> E
    E -->|同步函数| F --> H
    E -->|异步函数| G --> H
    H --> I

    J["工具调用出现参数校验错误时，SDK 的错误处理机制可以将错误作为工具调用结果反馈给模型，使模型有机会修正参数并再次调用。"]

    C -.-> J

    style A fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style B fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style C fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style D fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style E fill:#fff3d9,stroke:#e6c77a,color:#222
    style F fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style G fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style H fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style I fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style J fill:#fff3d9,stroke:#e6c77a,color:#222
```

### 四、结果反馈阶段

```mermaid
flowchart TD
    A["ToolCallOutputItem"]
    B["后续模型请求"]
    C["MessageOutputItem"]

    A --> B --> C

    style A fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style B fill:#e8f1fc,stroke:#c5d8f0,color:#222
    style C fill:#e8f1fc,stroke:#c5d8f0,color:#222
```

## 8. 本次研究结论与未覆盖内容

本次研究掌握了 OpenAI Agents SDK 基础 Function Tool 的完整机制：SDK 通过装饰器将 Python 函数包装成 FunctionTool，利用函数签名、类型注解、默认值和 Docstring 自动生成参数 Schema；Agent 通过 tools 属性注册工具；Runner 在模型提出工具调用请求后，负责调度工具执行，SDK 完成参数解析、校验、本地函数调用和结果反馈。

本次明确不展开：

- Tool Guardrail
- Tool Approval / HITL
- RunContextWrapper
- Tool timeout、retry、并发控制
- MCP Tools
- Hosted Tools
- Agent-as-Tool