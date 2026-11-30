# SQLite Checkpoint 持久化与跨进程恢复

SqliteSaver 是 LangGraph 的一种 Checkpointer 实现，负责将工作流执行过程中产生的 Checkpoint 持久化到 SQLite 数据库。Checkpoint 包含对应的状态数据以及恢复执行所需的相关元数据。LangGraph 可以根据 thread_id 定位对应的工作流状态，并在恢复时利用 Checkpoint 中的信息继续执行。

InMemorySaver只是将当前数据通过python字典的方式保存，一旦发生中断等程序退出后所有数据都将丢失，为避免这一情况需要通过持久化存储来保障恢复进程的执行

Checkpointer 是 LangGraph 中负责 Checkpoint 保存和读取的机制。不同的 Checkpointer 可以使用不同的存储后端，例如内存、SQLite 或 PostgreSQL。它根据 thread_id 等配置信息定位对应的工作流执行状态，并负责保存和读取 Checkpoint。具体的数据组织和存储方式由对应的 Checkpointer 实现决定。

## 2. SQLite Checkpointer 如何保存 Checkpoint

通过SQLite中的 SqliteSaver（也是checkpointer的一种）来将每一个super-step对应的checkpoint中statesnapshot内容进行存储。Graph 在编译时通过 compile(checkpointer=checkpointer) 接入 SqliteSaver。在执行或恢复工作流时，LangGraph 根据传入的 config 中的 thread_id，通过 Checkpointer 读取或保存对应的 Checkpoint。通常不指定 checkpoint_id 时，会使用该 Thread 当前的最新状态；如果指定 checkpoint_id，则可以定位该 Thread 中的特定历史 Checkpoint。

from_conn_string() 用于根据数据库连接字符串创建 SqliteSaver，并通过上下文管理器管理连接的打开与关闭。setup() 用于初始化 Checkpoint 数据库所需的数据表。在当前使用的 3.1.3 版本中，SqliteSaver 会在需要时自动执行 setup()，因此实验代码不需要显式调用。

## 3. 跨进程恢复的完整执行过程

进程 A 首先通过 initial_state 初始化一个新的工作流，并使用接入了 SqliteSaver 的 Graph 执行任务。当工作流运行到需要人工审批的节点时，通过 interrupt() 进入 HITL 暂停状态。LangGraph 将当前工作流的 Checkpoint 通过 SqliteSaver 保存到 SQLite 数据库中。随后进程 A 结束，原来的 Python 进程、Graph 对象和 SqliteSaver 实例不再存在，但数据库中的 Checkpoint 数据仍然保留。

进程 B 启动后，需要重新连接进程 A 使用的 SQLite 数据库，并通过 compile(checkpointer=checkpointer) 重新构建兼容的 Graph。之后，LangGraph 就可以通过新 Graph 接入的 SqliteSaver 访问之前保存的 Checkpoint。

通过 get_state(config) 可以根据 thread_id 读取对应工作流的最新 StateSnapshot，检查其中的 values、next 和 tasks 等信息，确认之前的工作流处于等待审批的状态。

确认状态后，进程 B 使用 Command(resume=...) 提交人工审批结果，并通过 invoke() 恢复工作流。LangGraph 根据之前保存的 Checkpoint 恢复执行上下文，处理 interrupt() 的恢复结果，并继续执行后续节点，最终完成工作流。

## 4. InMemorySaver 与 SqliteSaver 的区别

| 对比维度 | InMemorySaver | SqliteSaver |
|---|---|---|
| 存储介质 | Python 进程内存 | SQLite 数据库文件 |
| 数据生命周期 | 依赖进程及 Saver 实例 | 可以跨进程保留 |
| 进程退出后 | 内存数据丢失 | 数据仍保留在数据库中 |
| 适用场景 | 开发、测试、短期实验 | 本地开发、测试、轻量级应用 |
| 跨进程恢复 | 不支持独立实例之间共享状态 | 连接同一数据库时支持 |

## 5. Checkpoint、Store 与业务数据库

Checkpoint：保存工作流执行过程中的状态和恢复信息，主要用于暂停、恢复和历史状态检查。

Store：保存跨 Thread 使用的长期数据，例如用户偏好、习惯和长期记忆。

业务数据库：保存需要长期管理的业务事实，例如用户、订单、工单、支付记录和业务执行结果。外部文件通常由文件或对象存储管理，数据库保存其引用和元数据。

## 6. 工程应用与局限

SQLite 基于本地文件存储，适合本地开发、测试和轻量级应用。当前同步 SqliteSaver 主要面向轻量级场景，不适合多线程高并发工作负载。当应用需要多工作进程并发访问、分布式部署或更强的扩展能力时，可以评估 PostgreSQL 等服务端数据库及相应的 LangGraph Checkpointer 实现。

但更换数据库并不能自动解决所有生产环境问题。实际工程还需要在应用层考虑幂等性、重试与异常恢复、外部副作用管理，以及数据库连接、并发控制和数据备份等问题。


