# LangGraph Store：跨 Thread 数据共享与持久化边界

## 1. Store 的设计目的与 Checkpoint 的区别

Store 负责跨 Thread 的共享数据访问；如果需要跨进程访问，则需要使用具备持久化能力的 Store 实现。

- **Store**：存储跨 Thread 的长期使用的数据
- **Checkpoint**：存储在不同 Super-step 对应的时间点的 State 快照

在真实工单场景中，不同工作流 Thread 可能需要读取同一用户之前产生的业务数据，因此需要 Store 实现跨 Thread 共享。如果这些工作流还可能运行在不同进程中，则需要使用持久化 Store。

## 2. Store 的基本数据模型

InMemoryStore 将数据保存在当前 Python 进程的内存中。只要 Store 实例仍然存在，数据就可以继续访问；进程退出后，内存数据丢失，因此适合开发和测试。

- **Namespace**：通过用户的 user_id 来定位到不同用户存储数据。
- **Key**：定位不同业务记录。
- **Value**：存储当前 user 的具体数据内容，例如 theme、language 等内容。

读取 Store 通过 Namespace 中的 user_id 来定位不同用户后，通过 Key 来定位业务记录，然后输出 Value 的相关具体数据内容。

### Namespace 的层级组织方式

通过 Namespace 的层级结构组织数据，并通过前缀搜索获取某个范围内的记录。

## 3. Store 核心 API

- **put()**：写入与重复写入行为，根据 Namespace 和 Key 写入或更新记录。
- **get()**：精确读取及不存在时的返回结果。
- **search()**：Namespace 前缀搜索查找多条记录。
- **实验 41a 的关键验证结果：**

1. 使用 `put()` 写入用户数据，写入成功。
2. 使用 `get()` 根据 Namespace 和 Key 精确读取，成功获取对应的 Store Item；不存在的记录返回 `None`。
3. 使用相同的 Namespace 和 Key 再次执行 `put()`，原有记录被更新，没有产生第二条记录。
4. 使用 `search()` 搜索 Namespace 前缀，成功获取该范围内的多条记录。
5. 不同 Namespace 下的记录相互独立。例如 Alice 的 preferences 和 orders 分别属于不同的数据空间。

**实验结论：** Store 通过 Namespace + Key 定位具体记录，`put()` 支持写入和更新，`get()` 支持精确读取，`search()` 支持按照 Namespace 前缀查找多条记录。

## 4. Store 与 LangGraph Graph 集成

- **创建 Store 实例**：`store = InMemoryStore()`
- **compile(store=store) 的作用**：通过 compile 将 Store 注入到一张可执行的 Graph 中，后续通过 Runtime 可直接进行访问。
- **Runtime 与 runtime.store。**

`context_schema` 用来定义 Context 的数据结构，例如 `user_id`。

每次调用 Graph 时，可以传入不同的 `context`，Node 再通过 `runtime.context.user_id` 获取当前用户身份。

### 编译时注入与运行时动态操作的区别

将 Store 注入到 Graph 中，在创建和注入时，具备的是存储能力和操作接口。而后续的 Runtime 运行时动态操作能在执行期间访问 Store 这个实例，以及它提供的操作接口。

### 执行流程

```text
创建 Store 实例
      ↓
compile(store=store)
      ↓
Graph 获得 Store 访问能力
      ↓
调用 Graph，传入 Context
      ↓
Node 通过 runtime.store 访问 Store
      ↓
根据 runtime.context.user_id
动态构造 namespace、key、value
```

## 5. 跨 Thread 共享与用户隔离

- **thread_id**：标识 LangGraph 中一条持久化工作流执行线程，用于区分不同 Thread 的 Checkpoint 状态。 它不完全等同于一个工单或一次工作流调用。
- **user_id**：是用来在 Store 中区分不同用户存储的相关信息。

- Thread 与 Store 之间的关系是隔离维度不同，但可以配合使用。
- 不同 Thread 之间可以通过 Namespace + Key 定义到同一个 Store 来实现不同 Thread 读取同一个数据内容。

不同 Thread 能否共享数据，关键不在于它们的 thread_id 是否相同，而在于它们是否访问同一个 Store 实例中的相同 Namespace + Key。

通过 Namespace 中的 user_id 来实现用户数据隔离。

- **实验 41b 的验证结果：Alice 在 Thread A 写入，Thread B 成功读取；Bob 在 Thread C 读取返回 None。**

## 6. Store 生命周期、持久化边界与工程应用

Store 实例可以通过 InMemoryStore 的方式将数据内容以 Python 对象的形式存储，但程序中断或关闭会导致数据丢失，适合开发或测试。

- **同一个 Store 实例**：通过 Namespace 中的 user_id 区分不同用户。
- **不同 Store 实例**：它们本身就拥有各自独立的数据，不会因为 Namespace 和 Key 相同就共享数据。

- **实验 41c 的关键验证结果：实验通过两次独立运行 Python 程序，模拟不同进程对同一用户数据的写入和读取。**


**进程 A：写入数据**

创建 InMemoryStore 实例，将 Alice 的偏好数据写入：

- Namespace：`("users", "alice", "preferences")`
- Key：`user_preference`
- Value：`{"theme": "dark", "language": "Chinese"}`

运行结果：写入成功。

**进程 B：读取数据**

重新运行 Python 程序，创建新的 InMemoryStore 实例，并使用相同的 Namespace 和 Key 读取数据。

运行结果：`None`。

**实验结论：**

两次程序运行分别创建了不同的 InMemoryStore 实例。由于 InMemoryStore 只在当前实例的内存中保存数据，因此进程 A 写入的数据无法被进程 B 中新创建的实例读取。

该实验验证了 InMemoryStore 不具备跨进程持久化能力。若需要在进程重启后继续访问之前的数据，需要使用具备持久化能力的 Store 实现。


InMemoryStore 的数据生命周期受 Store 实例和 Python 进程生命周期限制。进程退出后，内存数据无法继续保留；同一进程中创建新的 Store 实例，也不会自动获得旧实例的数据。

### Store 与 Checkpointer 的区别

| 机制 | 管理的数据 | 主要用途 |
|---|---|---|
| Store | 跨 Thread 的共享业务数据 | 不同工作流共享用户资料、偏好、业务记录 |
| Checkpointer | 单个 Thread 的工作流状态快照 | 工作流恢复、暂停、继续执行 |

Thread 管的是同一工作流中这条执行线是谁，Store 管的是这份长期记忆或数据属于谁。两套机制之间互相隔离，但不影响在同一用户之间互相配合，多条 Thread 来共享一个 user namespace。

### 工单项目中的潜在应用场景
同一用户提交多个工单，每个工单可以对应不同的 thread_id。



使用 user_id 构造 Namespace，保存用户历史工单信息、偏好等共享业务数据。



新工单进入时，新的 Thread 可以通过 Store 读取该用户之前的业务数据。



Checkpoint 负责保存每个工单工作流自己的执行状态。



Interrupt 负责在需要人工审核时暂停工作流。



SQLite Checkpointer 负责持久化工作流状态，使其能够在进程重启后恢复。



Store 如果也需要跨进程保留用户数据，则应选择持久化 Store。

