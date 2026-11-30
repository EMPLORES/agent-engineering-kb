
from pathlib import Path
from tempfile import gettempdir
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt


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
    print("========== Experiment40a ==========")
    print("进程 A：执行工作流并暂停")
    print(f"SQLite 数据库：{DB_PATH}")

    initial_state = {
        "task_id": "T001",
        "description": "执行一笔需要人工审批的业务任务",
        "approved": False,
        "reviewer": "",
        "approval_status": "pending",
        "execution_result": ""
    }

    with SqliteSaver.from_conn_string(str(DB_PATH)) as checkpointer:

        graph = build_graph(checkpointer)

        result = graph.invoke(initial_state, CONFIG)

        print("\n========== 工作流暂停结果 ==========")
        print("Interrupt 信息：")
        print(result.get("__interrupt__"))

        snapshot = graph.get_state(CONFIG)

        print("\n========== 暂停时的 StateSnapshot ==========")
        print("Values：", snapshot.values)
        print("Next：", snapshot.next)
        print("Checkpoint ID：",
              snapshot.config["configurable"].get("checkpoint_id"))
        print("Tasks：", snapshot.tasks)

        history = list(checkpointer.list(CONFIG))
        print("\nCheckpoint 历史数量：", len(history))

    print("\n进程 A 即将结束，SQLite 连接已关闭。")


if __name__ == "__main__":
    main()
