
import sys

from langgraph.store.memory import InMemoryStore


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("write", "read"):
        print("Usage: python 04-labs/41c_langgraph_store_lifecycle.py write|read")
        return

    operation = sys.argv[1]

    # 每次程序启动，都会创建一个全新的 Store 实例
    store = InMemoryStore()

    namespace = ("users", "alice", "preferences")
    key = "user_preference"

    if operation == "write":
        print("========== 进程 A：写入数据 ==========")

        store.put(
            namespace,
            key,
            {"theme": "dark", "language": "Chinese"},
        )

        print("写入成功：", store.get(namespace, key))

    elif operation == "read":
        print("========== 进程 B：读取数据 ==========")

        item = store.get(namespace, key)

        print("读取结果：", item)


if __name__ == "__main__":
    main()
