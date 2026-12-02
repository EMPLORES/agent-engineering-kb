
from dataclasses import dataclass
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.store.memory import InMemoryStore


# 1. 定义 Graph State
class State(TypedDict, total=False):
    operation: str
    preference: dict
    result: dict | None


# 2. 定义运行时 Context
@dataclass
class Context:
    user_id: str


# 3. 定义 Node
def manage_preference(
    state: State,
    runtime: Runtime[Context],
) -> State:

    # 从 Runtime 获取当前用户
    user_id = runtime.context.user_id

    # 根据 user_id 构建用户专属 namespace
    namespace = ("users", user_id, "preferences")

    # 从 Runtime 获取编译时注入的 Store
    store = runtime.store

    if state["operation"] == "write":
        store.put(
            namespace,
            "user_preference",
            state["preference"],
        )

        print(f"[Node] 已为用户 {user_id} 写入偏好")

        return {
            "result": {"status": "written"}
        }

    elif state["operation"] == "read":
        item = store.get(
            namespace,
            "user_preference",
        )

        if item is None:
            print(f"[Node] 用户 {user_id} 没有找到偏好数据")

            return {"result": None}

        print(f"[Node] 用户 {user_id} 读取到了偏好数据")

        return {
            "result": item.value
        }

    raise ValueError(f"Unknown operation: {state['operation']}")


def main():

    # 4. 创建 Store 和 Checkpointer
    store = InMemoryStore()
    checkpointer = InMemorySaver()

    # 5. 构建 Graph
    builder = StateGraph(
        State,
        context_schema=Context,
    )

    builder.add_node("manage_preference", manage_preference)
    builder.add_edge(START, "manage_preference")
    builder.add_edge("manage_preference", END)

    # 6. 编译时同时注入 Store 和 Checkpointer
    graph = builder.compile(
        store=store,
        checkpointer=checkpointer,
    )

    # 7. Thread A：Alice 写入偏好
    print("\n========== Thread A：Alice 写入 ==========")

    result_a = graph.invoke(
        {
            "operation": "write",
            "preference": {
                "theme": "dark",
                "language": "Chinese",
            },
        },
        config={
            "configurable": {
                "thread_id": "alice-thread-1"
            }
        },
        context=Context(user_id="alice"),
    )

    print("Thread A result:", result_a)

    # 8. Thread B：Alice 在另一个 Thread 读取
    print("\n========== Thread B：Alice 跨 Thread 读取 ==========")

    result_b = graph.invoke(
        {
            "operation": "read",
        },
        config={
            "configurable": {
                "thread_id": "alice-thread-2"
            }
        },
        context=Context(user_id="alice"),
    )

    print("Thread B result:", result_b)

    # 9. Thread C：Bob 尝试读取自己的偏好
    print("\n========== Thread C：Bob 用户隔离验证 ==========")

    result_c = graph.invoke(
        {
            "operation": "read",
        },
        config={
            "configurable": {
                "thread_id": "bob-thread-1"
            }
        },
        context=Context(user_id="bob"),
    )

    print("Thread C result:", result_c)


if __name__ == "__main__":
    main()
