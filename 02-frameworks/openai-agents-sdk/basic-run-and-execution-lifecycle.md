\# OpenAI Agents SDK：基础 Run 与执行生命周期



\## 一、实验目标与环境



\- 本次研究要解决的问题：基础流程运行和执行流转

\- openai-agents 版本：0.26.2

\- 使用的模型与兼容接口：DeepSeek v4.1 flash，兼容接口为OpenAI 接口

\- Experiment42 的作用与边界：



作用：通过真实 SDK 完成 Agent 创建、模型配置、Runner 执行，并检查 RunResult 的结构。



边界：本次只研究基础 Run 流程及其内部执行生命周期，没有专门研究 Tool、Handoff、Session、Tracing 等机制的完整实现。



\## 二、Agent：任务定义与配置



\- Agent 的基本职责：



通用 Agent：能够感知环境、采取行动以完成目标的智能系统。



SDK 的 Agent：用于定义和配置一个 Agent 实例，包含名称、指令、模型以及其他执行配置。



\- name：配置当前Agent的名称

\- instructions:定义 Agent 的行为指令、职责和任务要求

\- model ：指定 Agent 使用的模型或模型配置



创建 Agent 只完成对象的定义和配置，并不会自动调用模型或启动执行。实际执行需要通过 Runner 启动。



\## 三、Runner：执行入口与职责



\- Runner.run() 是 SDK 提供的统一执行入口，负责启动 Agent Run，并将执行交由内部 Runner 管理。

\- AgentRunner.run() ：负责将当前的配置处理，运行环境准备，资源管理，RunConfig 处理、Tracing 和输入 Guardrail 等准备工作，以及资源清理，然后将具体核心运转交给\_run\_impl()

\- DEFAULT\_AGENT\_RUNNER 是 SDK 提供的默认 AgentRunner 实例，负责承接 Runner 的实际执行工作。



执行入口和内部执行管理的分离将职责分离开，进而实现解耦和统一入口，各自负责不同的职责



\## 四、AgentRunner：Run 执行生命周期



\- \_run\_impl() 的职责：初始化状态，管理整个Run的生命周期

\- RunState 的作用：RunState 用于承载一次 Run 的执行状态，包括当前 Agent、执行进度、已有的执行信息等。发生 Interrupt 时，SDK 可以通过 RunResult 提供的状态保存机制，将执行状态转换为可保存的状态对象，后续使用该状态恢复执行，而不是简单地从头开始。

\- while 执行循环

\- run\_single\_turn() 的职责：run\_single\_turn() 负责推进一次 Agent Turn，处理该轮执行中的模型交互及相关执行步骤，并将结果交还给 \_run\_impl()



\- turn\_result.next\_step ：具体分为了NextStepFinalOutput，NextStepHandoff以及NextStepInterruption



当判断结果为NextStepFinalOutput时，SDK执行输出 Guardrail，完成必要的结果处理，构建并返回 RunResult



当判断结果为NextStepHandoff时，SDK执行交接切换当前 Agent，继续 Run 循环



另外还有NextStepInterruption的处理，SDK 返回包含中断信息的 RunResult，过 RunResult 提供的 to\_state() 获取可保存的 RunState，再使用保存的状态恢复执行



FinalOutput：输出最终结果，面向对象直接为用户



Handoff：交接机制，将当前Agent切换为目标Agent进而继续循环



Interruption：中断机制，SDK 返回包含中断信息的 RunResult，后续可以通过 RunResult 提供的 to\_state() 获取可保存的 RunState，再使用保存的状态恢复执行



\## 五、RunResult：执行结果



\- RunResult 是 SDK 返回的执行结果对象，承载一次 Run 的最终输出、运行过程中产生的结构化项目、模型原始响应以及 Guardrail 等相关执行信息，主要供开发人员和上层应用使用。



\- final\_output：输出最终结果，面向对象为用户/业务调用者

\- new\_items（运行项）：包含运行中产生的丰富的运行项，适用于日志，UI展示和调试

\- raw\_responses（原始响应）：运行中每次模型调用产生的初始Modelresponse列表，用于提供商级诊断和深度检查

\- RunResult 与 RunState 的关系：循环结束给出runresult的内容中存在to\_state方法获取可保存的 RunState，包括当前 Agent、执行进度、已有的执行结果等



面向业务使用：runresult，final\_output，



用于调试和检查：new\_items，raw\_responses



\## 六、完整执行流程



Agent

&#x20; │

&#x20; ▼

Runner.run()

&#x20; │

&#x20; ▼

AgentRunner.run()

&#x20; │

&#x20; ▼

AgentRunner.\_run\_impl()

&#x20; │

&#x20; ├── 初始化和维护 RunState

&#x20; │

&#x20; ├── while 执行循环

&#x20; │      │

&#x20; │      ▼

&#x20; │   run\_single\_turn()

&#x20; │      │

&#x20; │      ▼

&#x20; │   turn\_result.next\_step

&#x20; │      │

&#x20; │      ├── FinalOutput

&#x20; │      ├── Handoff

&#x20; │      ├── 继续执行

&#x20; │      └── Interruption

&#x20; │

&#x20; ▼

RunResult



\## 七、本次研究结论与未覆盖内容



\- 本次已经掌握的机制：Agent 的创建和配置。



Runner 的统一执行入口。



AgentRunner 的执行管理职责。



\_run\_impl() 的 Run 生命周期管理。



run\_single\_turn() 的单轮执行职责。



RunState 的状态维护和恢复用途。



RunResult 的结果承载职责。



FinalOutput、Handoff、Interruption 等执行流转。



\- 本次没有深入研究的机制/ 后续学习时需要继续研究的内容



Tool 的真实 SDK 调用机制。



Handoff 的完整 SDK 实现。



Session 与持久化。



Human-in-the-Loop。



Guardrail 的详细执行机制。



Tracing 的完整实现。

