# OpenAI Agents SDK：Sessions 与会话历史管理机制

## 1. 实验目标与环境

### Experiment47 目标

- 验证 SQLiteSession 如何在不同实例、不同 Run 之间恢复历史。
- 验证 Session 如何管理特定会话的历史条目。
- 研究 Runner 如何读取历史、组织模型输入，以及如何保存本轮交互。

**实验环境：**

- openai-agents 版本：0.26.2
- 使用的模型：DeepSeek v4.1 flash
- 兼容接口：阿里云百炼提供的 OpenAI 兼容 Chat Completions 接口

Agent 通常需要在多轮运行中延续上下文。需要验证历史是否真正保存在 Session 中，以及重新创建 Session 实例后能否通过相同的存储位置和 session_id 恢复历史，而不是仅依赖当前 Python 对象中的临时状态。

## 2. Session 基础概念与接口

- **Session**：管理和恢复特定会话的交互历史。
- **TResponseInputItem**：SDK 使用的模型输入条目类型。
- **Session**：管理的是特定会话的交互历史，而不是长期记忆系统。
- **Runner**：协调运行、历史读取、输入准备和结果保存。
- **RunContext**：运行期间为 Agent、Tool 等提供应用上下文和依赖。

Session 历史经过组织后进入模型输入，不是转换成 RunContext。

## 3. SQLiteSession：会话历史持久化

- **session_id**：标识并定位数据库中的特定会话。
- **db_path**：SQLite 数据库文件的存储路径。

### 相关操作

- `add_items()`：往 Session 加数据。
- `get_items()`：从 Session 读数据。
- `clear_session()`：清空当前 Session 的会话历史。

SQLiteSession 通过 db_path 定位 SQLite 数据库，通过 session_id 定位其中的特定会话，因此重新创建实例后可以恢复已有历史。

## 4. Runner 与 Session 的协作机制

这是本次研究的核心部分。

Runner 执行前调用 `prepare_input_with_session()`，SDK 从 Session 读取已有历史，SDK 规范化历史和本轮新输入。只有配置了 `session_input_callback`，才由 Callback 决定如何筛选、重排或组织输入；未配置 Callback 时，SDK 默认组合历史和本轮新输入。

### prepare_input_with_session() 职责

1. Runner 执行前调用 `prepare_input_with_session()`。
2. SDK 从 Session 读取已有历史。
3. 将历史规范化为模型输入条目。
4. 将本轮新输入规范化。
5. 如果配置了 `session_input_callback`，则调用 Callback 组织模型输入；没有配置时，默认组合历史与新输入。
6. 返回准备好的模型输入，以及本轮需要追加到 Session 的新输入条目。

### save_result_to_session() 职责

- 处理本轮原始输入和本轮尚未持久化的运行结果条目。
- 通过 `run_item_to_input_item()` 将适用的 RunItem 转换为 TResponseInputItem。
- 对待保存条目进行必要的规范化与通过 fingerprint 等机制去重。
- 最终通过 `_session_add_items()` 调用 `session.add_items()`，写入 Session。

### RunItem → TResponseInputItem 转换

RunItem 属于 SDK 的运行结果层，包含本轮运行产生的消息、工具调用、工具输出、Handoff 等信息。

TResponseInputItem 属于模型输入层，表示后续可以重新组织并提供给模型的交互条目。

SDK 通过 `run_item_to_input_item()` 将运行结果转换为适合会话历史保存和后续模型输入使用的条目。

## 5. session_input_callback：模型输入历史控制

这是本次源码研究的重要补充。

`session_input_callback` 接收 SDK 从 Session 读取并规范化后的 history，以及当前 Run 的 new_input。开发者可以通过 Callback 对两部分内容进行筛选、重排或重组，返回本轮实际提供给模型的输入列表。

### history 和 new_input 分别是

- **history**：累计历史条目信息。
- **new_input**：用户刚刚输入的新问题。
- **Callback 对模型输入的修改**并不会删除数据库中原有历史。

### Callback 参数

| 参数 | 含义 |
|---|---|
| history | SDK 从 Session 中读取并规范化后的已有历史条目 |
| new_input | 当前 Run 的新输入 |
| Callback 返回值 | 开发者组织后的本轮模型输入列表 |

Callback 不是每次 Run 都必然触发。只有配置了 `session_input_callback`，SDK 才会调用它。

SDK 会识别 Callback 返回结果中哪些条目来自旧历史、哪些属于本轮新输入，避免把旧历史再次作为新输入追加保存。

Callback 只控制本轮模型能够看到的历史，不会直接删除 Session 中已有的历史。

## 6. 实验记录与验证

### 实验观察

- 首次运行后 items 数量为 3。
- 重新打开 Session 后恢复 3 条。
- 第二次运行成功读取订单号 A1001。
- 第二次运行后 items 数量为 6。

### 结论边界

实验验证了历史持久化、恢复和跨轮次上下文延续。

但由于没有打印所有 items 的具体内容，不能仅凭数量推断每条记录的具体构成。具体读写、转换和去重行为应归入源码研究结论。

## 7. 完整执行流程

```text
Runner.run()
    ↓
prepare_input_with_session()
    ↓
读取 Session 历史
    ↓
规范化历史与本轮新输入
    ↓
是否配置 session_input_callback？
    ├── 是：Callback 组织模型输入
    └── 否：默认组合历史与新输入
    ↓
Agent 执行
    ↓
产生 RunItem
    ↓
save_result_to_session()
    ↓
处理 original_input 与 RunItem
    ↓
转换、规范化与去重
    ↓
_session_add_items()
    ↓
session.add_items()
    ↓
Session 保存累计历史
```

## 8. 核心结论与研究边界

Session 中保存的历史与本轮实际提供给模型的输入并不一定完全相同。开发者可以通过 `session_input_callback` 控制模型本轮看到的历史，而不改变数据库中原有的历史记录。

- Session 管理会话历史，不等于长期记忆。
- **RunItem**：描述本次运行发生的交互和操作。
- **TResponseInputItem**：表示可以保存、重新组织并提供给模型的交互内容。
- Callback 改变模型看到的历史，不直接改写已保存的历史。
- 本次没有研究的高级存储机制不展开。