
from langgraph.store.memory import InMemoryStore


def print_item(item):
    if item is None:
        print("None")
        return

    print({
        "namespace": item.namespace,
        "key": item.key,
        "value": item.value,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    })


def main():
    # 1. 创建一个纯内存 Store
    store = InMemoryStore()

    # 2. 定义不同用户、不同数据类型的 namespace
    alice_profile = ("users", "alice", "profile")
    alice_orders = ("users", "alice", "orders")
    bob_profile = ("users", "bob", "profile")

    # 3. put：写入数据
    store.put(
        alice_profile,
        "preferences",
        {"theme": "dark", "language": "Chinese"},
    )

    store.put(
        alice_orders,
        "order-001",
        {"product": "keyboard", "status": "shipped"},
    )

    store.put(
        bob_profile,
        "preferences",
        {"theme": "light", "language": "English"},
    )

    print("\n========== 4. get：按 namespace + key 获取 ==========")

    item = store.get(alice_profile, "preferences")
    print_item(item)

    print("\n========== 5. get：查询不存在的数据 ==========")

    missing_item = store.get(alice_profile, "not-exist")
    print_item(missing_item)

    print("\n========== 6. 重复 key 写入：观察覆盖行为 ==========")

    store.put(
        alice_profile,
        "preferences",
        {"theme": "light", "language": "Chinese"},
    )

    # 再次读取原来的位置
    print("覆盖后的 preferences：")
    print_item(store.get(alice_profile, "preferences"))

    # 搜索 Alice 的 profile
    print("Alice profile 下的全部记录：")
    for item in store.search(alice_profile):
        print_item(item)

    updated_item = store.get(alice_profile, "preferences")
    print_item(updated_item)

    print("\n========== 7. search：搜索 Alice 的全部数据 ==========")

    alice_items = store.search(("users", "alice"))

    for item in alice_items:
        print_item(item)

    print("\n========== 8. search：搜索 Alice 的 profile ==========")

    profile_items = store.search(alice_profile)

    for item in profile_items:
        print_item(item)

    print("\n========== 9. search：搜索所有 users ==========")

    all_user_items = store.search(("users",))

    for item in all_user_items:
        print_item(item)

    print("\n========== 10. 验证不同用户的数据 ==========")

    bob_item = store.get(bob_profile, "preferences")
    print_item(bob_item)


if __name__ == "__main__":
    main()
