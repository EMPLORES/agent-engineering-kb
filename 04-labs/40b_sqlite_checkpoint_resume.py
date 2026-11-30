
from pathlib import Path
from tempfile import gettempdir
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt, Command


DB_PATH = Path(__file__).resolve().parent.parent / "runtime-data" / "experiment40_checkpoints.sqlite"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

THREAD_ID = "experiment40-T001"

CONFIG = {
    "configurable": {
        "thread_id": THREAD_ID
    }
}


class ApprovalState(TypedDict):
    task_id: str
    description: str
    approved: bool
    reviewer: str
    approval_status: str
    execution_result: str


def request_approval(state: ApprovalState):
    response = interrupt({
        "task_id": state["task_id"],
        "description": state["description"],
        "question": "是否批准执行这项任务？"
    })

    return {
        "approved": response["approved"],
        "reviewer": response["reviewer"],
        "approval_status": (
            "approved" if response["approved"] else "rejected"
        )
    }


def execute_task(state: ApprovalState):
    return {
        "execution_result": (
            f"任务 {state['task_id']} 已执行，"
            f"审核人：{state['reviewer']}"
        )
    }


def reject_task(state: ApprovalState):
    return {
        "execution_result": (
            f"任务 {state['task_id']} 被拒绝，"
            f"审核人：{state['reviewer']}"
        )
    }


def route_after_approval(state: ApprovalState):
    if state["approved"]:
        return "execute_task"

    return "reject_task"


def build_graph(checkpointer):
    builder = StateGraph(ApprovalState)

    builder.add_node("request_approval", request_approval)
    builder.add_node("execute_task", execute_task)
    builder.add_node("reject_task", reject_task)

    builder.add_edge(START, "request_approval")

    builder.add_conditional_edges(
        "request_approval",
        route_after_approval
    )

    builder.add_edge("execute_task", END)
    builder.add_edge("reject_task", END)

    return builder.compile(checkpointer=checkpointer)


def main():
    print("========== Experiment40b ==========")
    print("进程 B：读取并恢复工作流")
    print(f"SQLite 数据库：{DB_PATH}")

    if not DB_PATH.exists():
        raise FileNotFoundError(
            "没有找到 SQLite 数据库，请先运行 Experiment40a。"
        )

    with SqliteSaver.from_conn_string(str(DB_PATH)) as checkpointer:

        graph = build_graph(checkpointer)

        snapshot = graph.get_state(CONFIG)

        print("\n========== 从 SQLite 读取的 StateSnapshot ==========")
        print("Values：", snapshot.values)
        print("Next：", snapshot.next)
        print("Checkpoint ID：",
              snapshot.config["configurable"].get("checkpoint_id"))
        print("Tasks：", snapshot.tasks)

        if not snapshot.values or not snapshot.next:
            raise RuntimeError(
                "没有找到等待恢复的工作流，请检查进程 A 是否成功暂停。"
            )

        print("\n========== 恢复工作流 ==========")

        result = graph.invoke(
            Command(
                resume={
                    "approved": True,
                    "reviewer": "管理员"
                }
            ),
            config=CONFIG
        )

        print("恢复后的最终结果：")
        print(result)

        final_snapshot = graph.get_state(CONFIG)

        print("\n========== 最终 StateSnapshot ==========")
        print("Values：", final_snapshot.values)
        print("Next：", final_snapshot.next)

        history = list(checkpointer.list(CONFIG))
        print("\nCheckpoint 历史数量：", len(history))

    print("\n进程 B 执行完成，SQLite 连接已关闭。")


if __name__ == "__main__":
    main()
