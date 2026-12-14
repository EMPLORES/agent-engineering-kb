from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import TypedDict
from unittest.mock import patch
import json
import os

from dotenv import load_dotenv
from openai import OpenAI

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.store.sqlite import SqliteStore
from langgraph.types import Command, interrupt

load_dotenv()


# ============================================================
# 0. Runtime paths and context
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DATA_DIR = PROJECT_ROOT / "runtime-data"
CHECKPOINT_DB_PATH = RUNTIME_DATA_DIR / "checkpoints" / "ticket_checkpoints.sqlite"
STORE_DB_PATH = RUNTIME_DATA_DIR / "stores" / "customer_support_store.sqlite"

ALLOWED_QUEUES = {
    "Account Support",
    "Technical Support",
    "Order Support",
}


@dataclass
class TicketContext:
    customer_id: str


class TicketState(TypedDict):
    ticket_id: str
    customer_id: str
    user_message: str

    is_valid: bool
    validation_error: str

    category: str
    priority: str
    matched_categories: list[str]
    confidence: str
    classification_reason: str
    classification_error: str

    customer_context: dict | None

    assigned_queue: str
    routing_reason: str
    ticket_status: str
    result: str

    selected_queue: str
    reviewer: str
    review_note: str

    processing_steps: list[str]


@contextmanager
def open_project_resources(checkpoint_path: Path, store_path: Path):
    """Open both SQLite resources and compile a graph using them."""
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    store_path.parent.mkdir(parents=True, exist_ok=True)

    with ExitStack() as stack:
        checkpointer = stack.enter_context(
            SqliteSaver.from_conn_string(str(checkpoint_path))
        )
        store = stack.enter_context(
            SqliteStore.from_conn_string(str(store_path))
        )
        store.setup()
        graph = build_ticket_graph(checkpointer=checkpointer, store=store)
        yield graph, store


@contextmanager
def open_production_graph():
    """Open the project's persistent SQLite databases."""
    with open_project_resources(CHECKPOINT_DB_PATH, STORE_DB_PATH) as resources:
        yield resources


# ============================================================
# 1. State helpers and validation
# ============================================================

def make_initial_state(
    ticket_id: str,
    customer_id: str,
    user_message: str,
) -> TicketState:
    return {
        "ticket_id": ticket_id,
        "customer_id": customer_id,
        "user_message": user_message,
        "is_valid": False,
        "validation_error": "",
        "category": "",
        "priority": "",
        "matched_categories": [],
        "confidence": "",
        "classification_reason": "",
        "classification_error": "",
        "customer_context": None,
        "assigned_queue": "",
        "routing_reason": "",
        "ticket_status": "",
        "result": "",
        "selected_queue": "",
        "reviewer": "",
        "review_note": "",
        "processing_steps": [],
    }


def validate_ticket(state: TicketState) -> dict:
    """Validate ticket_id, customer_id and user_message."""
    ticket_id = (state.get("ticket_id") or "").strip()
    customer_id = (state.get("customer_id") or "").strip()
    user_message = (state.get("user_message") or "").strip()

    errors = []
    if not ticket_id:
        errors.append("工单编号不能为空")
    if not customer_id:
        errors.append("客户编号不能为空")
    if not user_message:
        errors.append("用户问题不能为空")

    return {
        "is_valid": not errors,
        "validation_error": "；".join(errors),
        "processing_steps": state["processing_steps"] + ["validate_ticket"],
    }


def invalid_ticket(state: TicketState) -> dict:
    return {
        "ticket_status": "invalid",
        "processing_steps": state["processing_steps"] + ["invalid_ticket"],
    }


# ============================================================
# 2. Customer context: cross-thread Store integration
# ============================================================

def customer_namespace(customer_id: str) -> tuple[str, str, str]:
    return ("customers", customer_id, "support_context")


def load_customer_context(
    state: TicketState,
    runtime: Runtime[TicketContext],
) -> dict:
    """Load the customer's latest completed ticket from Store."""
    customer_id = runtime.context.customer_id
    if state["customer_id"] != customer_id:
        raise ValueError("State 中的 customer_id 与 Runtime Context 不一致")

    item = runtime.store.get(
        customer_namespace(customer_id),
        "latest_ticket",
    )

    return {
        "customer_context": item.value if item else None,
        "processing_steps": state["processing_steps"] + [
            "load_customer_context"
        ],
    }


# ============================================================
# 3. LLM classification and confidence gate
# ============================================================

def apply_confidence_gate(category: str, confidence: str) -> str:
    auto_route_categories = {"Account", "Technical", "Order"}
    if category in auto_route_categories and confidence != "High":
        return "Unknown"
    return category


def run_confidence_gate_tests() -> None:
    test_cases = [
        ("Account", "High", "Account"),
        ("Account", "Medium", "Unknown"),
        ("Account", "Low", "Unknown"),
        ("Technical", "High", "Technical"),
        ("Technical", "Medium", "Unknown"),
        ("Technical", "Low", "Unknown"),
        ("Order", "High", "Order"),
        ("Order", "Medium", "Unknown"),
        ("Order", "Low", "Unknown"),
        ("Unknown", "High", "Unknown"),
        ("Unknown", "Medium", "Unknown"),
        ("Unknown", "Low", "Unknown"),
        ("Multiple", "High", "Multiple"),
        ("Multiple", "Medium", "Multiple"),
        ("Multiple", "Low", "Multiple"),
    ]

    failures = []
    for index, (category, confidence, expected) in enumerate(test_cases, 1):
        actual = apply_confidence_gate(category, confidence)
        if actual != expected:
            failures.append(
                f"{index}: {category}+{confidence}: expected {expected}, got {actual}"
            )

    print("\n置信度门控测试：{}/{} 通过".format(
        len(test_cases) - len(failures), len(test_cases)
    ))
    if failures:
        raise AssertionError("\n".join(failures))


def classify_ticket(state: TicketState) -> dict:
    """Classify a ticket with DeepSeek; fail safely to manual review."""
    try:
        api_key = os.getenv("LANGGRAPH_API_KEY")
        base_url = os.getenv("LANGGRAPH_BASE_URL")
        model = os.getenv("LANGGRAPH_MODEL")
        if not api_key or not base_url or not model:
            raise ValueError("Missing API configuration")

        client = OpenAI(api_key=api_key, base_url=base_url)

        system_prompt = """
你是一个客服工单分类助手。

请根据用户提供的工单内容判断业务类别。
允许的类别：Account、Technical、Order、Unknown、Multiple。
信心等级：High、Medium、Low。
规则：
1. matched_categories 只能包含 Account、Technical、Order。
2. 没有匹配类别时，category 必须是 Unknown。
3. 同时涉及多个类别时，category 必须是 Multiple。
4. 只有一个匹配类别时，category 必须与该类别一致。
5. 不要为了给出分类而猜测。
6. 必须包含 category、matched_categories、confidence、reason 四个字段。
7. 只输出 JSON，不输出其他文字。
"""
        customer_context = state.get("customer_context")
        user_prompt = f"当前工单内容：{state['user_message']}"
        if customer_context:
            user_prompt += (
                "\n该客户最近一次已处理工单上下文（仅供参考，不得覆盖当前问题）："
                + json.dumps(customer_context, ensure_ascii=False)
            )

        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            max_tokens=300,
        )

        message = response.choices[0].message
        content = message.content
        if not content or not content.strip():
            raise ValueError("Empty model response")
        if response.choices[0].finish_reason == "length":
            raise ValueError("Model output was truncated")

        classification = json.loads(content)
        required = {"category", "matched_categories", "confidence", "reason"}
        if not required.issubset(classification):
            raise ValueError("Missing required fields")

        category = classification["category"]
        matched = classification["matched_categories"]
        confidence = classification["confidence"]
        reason = classification["reason"]

        allowed_categories = {"Account", "Technical", "Order", "Unknown", "Multiple"}
        allowed_matches = {"Account", "Technical", "Order"}
        allowed_confidence = {"High", "Medium", "Low"}

        if category not in allowed_categories:
            raise ValueError("Invalid category")
        if not isinstance(matched, list):
            raise ValueError("Invalid matched_categories")
        if not all(item in allowed_matches for item in matched):
            raise ValueError("Invalid matched category")
        if len(matched) != len(set(matched)):
            raise ValueError("Duplicate matched categories")
        if confidence not in allowed_confidence:
            raise ValueError("Invalid confidence")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("Invalid reason")
        if category == "Unknown" and matched:
            raise ValueError("Inconsistent Unknown classification")
        if category == "Multiple" and len(matched) < 2:
            raise ValueError("Inconsistent Multiple classification")
        if category in allowed_matches and matched != [category]:
            raise ValueError("Inconsistent single classification")

        category = apply_confidence_gate(category, confidence)
        return {
            "category": category,
            "matched_categories": matched,
            "confidence": confidence,
            "classification_reason": reason,
            "classification_error": "",
            "processing_steps": state["processing_steps"] + ["classify_ticket"],
        }

    except Exception as error:
        return {
            "category": "Unknown",
            "matched_categories": [],
            "confidence": "Low",
            "classification_reason": "模型调用或结果校验失败，需要人工处理",
            "classification_error": type(error).__name__,
            "processing_steps": state["processing_steps"] + ["classify_ticket"],
        }


def assess_priority(state: TicketState) -> dict:
    message = state["user_message"].lower()
    high_priority_keywords = ["紧急", "严重", "完全无法使用", "业务中断", "崩溃"]
    priority = "High" if any(word in message for word in high_priority_keywords) else "Normal"
    return {
        "priority": priority,
        "processing_steps": state["processing_steps"] + ["assess_priority"],
    }


# ============================================================
# 4. Routing and human-in-the-loop
# ============================================================

def assign_account_queue(state: TicketState) -> dict:
    return {
        "assigned_queue": "Account Support",
        "routing_reason": "账号类问题分配给账号支持团队",
        "processing_steps": state["processing_steps"] + ["assign_account_queue"],
    }


def assign_technical_queue(state: TicketState) -> dict:
    return {
        "assigned_queue": "Technical Support",
        "routing_reason": "技术类问题分配给技术支持团队",
        "processing_steps": state["processing_steps"] + ["assign_technical_queue"],
    }


def assign_order_queue(state: TicketState) -> dict:
    return {
        "assigned_queue": "Order Support",
        "routing_reason": "订单类问题分配给订单支持团队",
        "processing_steps": state["processing_steps"] + ["assign_order_queue"],
    }


def prepare_manual_review(state: TicketState) -> dict:
    """Persist the pending-review status before the interrupt node."""
    return {
        "assigned_queue": "Manual Triage",
        "routing_reason": "分类结果需要人工审核",
        "ticket_status": "pending_manual_review",
        "processing_steps": state["processing_steps"] + ["prepare_manual_review"],
    }


def request_manual_review(state: TicketState) -> dict:
    """Pause until a reviewer submits a valid routing decision."""
    review = interrupt({
        "ticket_id": state["ticket_id"],
        "customer_id": state["customer_id"],
        "user_message": state["user_message"],
        "category": state["category"],
        "matched_categories": state["matched_categories"],
        "confidence": state["confidence"],
        "classification_reason": state["classification_reason"],
        "classification_error": state["classification_error"],
        "priority": state["priority"],
        "customer_context": state.get("customer_context"),
        "available_queues": sorted(ALLOWED_QUEUES),
        "required_review_fields": ["selected_queue", "reviewer", "review_note"],
    })

    if not isinstance(review, dict):
        raise ValueError("人工审核结果必须是对象")

    selected_queue = review.get("selected_queue")
    reviewer = (review.get("reviewer") or "").strip()
    review_note = (review.get("review_note") or "").strip()

    if selected_queue not in ALLOWED_QUEUES:
        raise ValueError(f"不支持的处理队列：{selected_queue}")
    if not reviewer:
        raise ValueError("审核人不能为空")
    if not review_note:
        raise ValueError("审核说明不能为空")

    return {
        "selected_queue": selected_queue,
        "reviewer": reviewer,
        "review_note": review_note,
        "assigned_queue": selected_queue,
        "routing_reason": f"人工审核分配至 {selected_queue}；审核说明：{review_note}",
        "ticket_status": "manually_routed",
        "processing_steps": state["processing_steps"] + ["request_manual_review"],
    }


def finalize_ticket(state: TicketState) -> dict:
    category = state.get("category") or "Not Classified"
    priority = state.get("priority") or "Not Assessed"
    assigned_queue = state.get("assigned_queue") or "Not Assigned"
    routing_reason = state.get("routing_reason") or ""
    matched_text = ", ".join(state.get("matched_categories", [])) or "无匹配类别"
    confidence = state.get("confidence") or "不适用（未执行分类）"
    classification_reason = state.get("classification_reason") or "不适用（未执行分类）"
    classification_error = state.get("classification_error") or "无"

    if state["ticket_status"] == "invalid":
        status = "invalid"
        category = "Not Classified"
        priority = "Not Assessed"
        assigned_queue = "Not Assigned"
        routing_reason = f"工单验证失败：{state['validation_error']}"
    elif state["ticket_status"] == "manually_routed":
        status = "manually_routed"
    else:
        status = "routed"

    result = (
        f"工单编号：{state['ticket_id']}\n"
        f"客户编号：{state['customer_id']}\n"
        f"工单类别：{category}\n"
        f"优先级：{priority}\n"
        f"处理队列：{assigned_queue}\n"
        f"工单状态：{status}\n"
        f"分流说明：{routing_reason}\n"
        f"匹配类别：{matched_text}\n"
        f"置信度：{confidence}\n"
        f"分类理由：{classification_reason}\n"
        f"分类异常：{classification_error}\n"
        f"审核人：{state.get('reviewer') or '无'}\n"
        f"审核说明：{state.get('review_note') or '无'}\n"
    )

    return {
        "ticket_status": status,
        "result": result,
        "processing_steps": state["processing_steps"] + ["finalize_ticket"],
    }


# ============================================================
# 5. Store write and graph routing
# ============================================================

def save_customer_context(
    state: TicketState,
    runtime: Runtime[TicketContext],
) -> dict:
    """Persist a compact summary of the latest completed ticket."""
    customer_id = runtime.context.customer_id
    if state["customer_id"] != customer_id:
        raise ValueError("State 中的 customer_id 与 Runtime Context 不一致")

    value = {
        "ticket_id": state["ticket_id"],
        "category": state["category"],
        "priority": state["priority"],
        "assigned_queue": state["assigned_queue"],
        "ticket_status": state["ticket_status"],
        "routing_reason": state["routing_reason"],
    }
    runtime.store.put(
        customer_namespace(customer_id),
        "latest_ticket",
        value,
    )
    return {
        "processing_steps": state["processing_steps"] + ["save_customer_context"],
    }


def route_validation(state: TicketState) -> str:
    return "valid" if state["is_valid"] else "invalid"


def route_category(state: TicketState) -> str:
    return state["category"]


def route_after_finalize(state: TicketState) -> str:
    return "done" if state["ticket_status"] == "invalid" else "persist"


def build_ticket_graph(checkpointer, store):
    builder = StateGraph(TicketState, context_schema=TicketContext)

    builder.add_node("validate_ticket", validate_ticket)
    builder.add_node("invalid_ticket", invalid_ticket)
    builder.add_node("load_customer_context", load_customer_context)
    builder.add_node("classify_ticket", classify_ticket)
    builder.add_node("assess_priority", assess_priority)

    builder.add_node("assign_account_queue", assign_account_queue)
    builder.add_node("assign_technical_queue", assign_technical_queue)
    builder.add_node("assign_order_queue", assign_order_queue)
    builder.add_node("prepare_manual_review", prepare_manual_review)
    builder.add_node("request_manual_review", request_manual_review)

    builder.add_node("finalize_ticket", finalize_ticket)
    builder.add_node("save_customer_context", save_customer_context)

    builder.add_edge(START, "validate_ticket")
    builder.add_conditional_edges(
        "validate_ticket",
        route_validation,
        {"valid": "load_customer_context", "invalid": "invalid_ticket"},
    )

    builder.add_edge("invalid_ticket", "finalize_ticket")
    builder.add_edge("load_customer_context", "classify_ticket")
    builder.add_edge("classify_ticket", "assess_priority")

    builder.add_conditional_edges(
        "assess_priority",
        route_category,
        {
            "Account": "assign_account_queue",
            "Technical": "assign_technical_queue",
            "Order": "assign_order_queue",
            "Unknown": "prepare_manual_review",
            "Multiple": "prepare_manual_review",
        },
    )

    builder.add_edge("assign_account_queue", "finalize_ticket")
    builder.add_edge("assign_technical_queue", "finalize_ticket")
    builder.add_edge("assign_order_queue", "finalize_ticket")
    builder.add_edge("prepare_manual_review", "request_manual_review")
    builder.add_edge("request_manual_review", "finalize_ticket")

    builder.add_conditional_edges(
        "finalize_ticket",
        route_after_finalize,
        {"persist": "save_customer_context", "done": END},
    )
    builder.add_edge("save_customer_context", END)

    return builder.compile(checkpointer=checkpointer, store=store)


# ============================================================
# 6. Ticket entry and human resume helpers
# ============================================================

def ticket_config(ticket_id: str) -> dict:
    return {"configurable": {"thread_id": ticket_id}}


def start_ticket(
    graph,
    ticket_id: str,
    customer_id: str,
    user_message: str,
):
    """Start a ticket. Manual-review tickets return with __interrupt__."""
    initial_state = make_initial_state(ticket_id, customer_id, user_message)
    return graph.invoke(
        initial_state,
        config=ticket_config(ticket_id),
        context=TicketContext(customer_id=customer_id),
    )


def resume_ticket(graph, ticket_id: str, customer_id: str, review_result: dict):
    """Resume a paused ticket with the same thread_id and customer context."""
    config = ticket_config(ticket_id)
    snapshot = graph.get_state(config)
    if not snapshot.values or not snapshot.next:
        raise RuntimeError(f"工单 {ticket_id} 没有可恢复的暂停状态")
    if snapshot.values.get("customer_id") != customer_id:
        raise ValueError("提供的 customer_id 与该工单 Checkpoint 中的客户编号不一致")
    if snapshot.values.get("ticket_status") != "pending_manual_review":
        raise RuntimeError(f"工单 {ticket_id} 当前不处于等待人工审核状态")

    return graph.invoke(
        Command(resume=review_result),
        config=config,
        context=TicketContext(customer_id=customer_id),
    )


# ============================================================
# 7. Deterministic integration tests (all use SQLite, not InMemorySaver)
# ============================================================

def make_mock_llm_response(classification: dict):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(classification, ensure_ascii=False)
                ),
                finish_reason="stop",
            )
        ]
    )


def make_mock_llm_response_content(content: str):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content),
                finish_reason="stop",
            )
        ]
    )


def invoke_with_mock_classification(graph, initial_state, classification=None, failure=None):
    mock_env = {
        "LANGGRAPH_API_KEY": "mock-api-key",
        "LANGGRAPH_BASE_URL": "https://mock.example.com/v1",
        "LANGGRAPH_MODEL": "mock-model",
    }
    with patch.dict(os.environ, mock_env):
        with patch(f"{__name__}.OpenAI") as mock_openai:
            create = mock_openai.return_value.chat.completions.create
            if failure == "api_error":
                create.side_effect = ConnectionError("Simulated API connection failure")
            elif failure == "invalid_json":
                create.return_value = make_mock_llm_response_content("{invalid json")
            elif failure == "invalid_category":
                create.return_value = make_mock_llm_response({
                    "category": "Billing",
                    "matched_categories": [],
                    "confidence": "High",
                    "reason": "Simulated invalid category",
                })
            else:
                create.return_value = make_mock_llm_response(classification)
            return graph.invoke(
                initial_state,
                config=ticket_config(initial_state["ticket_id"]),
                context=TicketContext(customer_id=initial_state["customer_id"]),
            )


def complete_manual_review(graph, ticket_id: str, customer_id: str):
    return resume_ticket(
        graph,
        ticket_id,
        customer_id,
        {
            "selected_queue": "Technical Support",
            "reviewer": "测试审核员",
            "review_note": "根据工单内容完成测试分流",
        },
    )


def run_confidence_routing_integration_tests() -> None:
    test_cases = [
        {
            "title": "Account + High",
            "message": "我登录账号时提示密码错误",
            "classification": {"category": "Account", "matched_categories": ["Account"], "confidence": "High", "reason": "账号问题，置信度高"},
            "expected_category": "Account",
            "expected_queue": "Account Support",
            "manual": False,
            "expected_route": "assign_account_queue",
        },
        {
            "title": "Account + Medium",
            "message": "我登录账号时提示密码错误",
            "classification": {"category": "Account", "matched_categories": ["Account"], "confidence": "Medium", "reason": "账号问题，置信度中等"},
            "expected_category": "Unknown",
            "expected_queue": "Technical Support",
            "manual": True,
            "expected_route": "prepare_manual_review",
        },
        {
            "title": "Account + Low",
            "message": "我登录账号时提示密码错误",
            "classification": {"category": "Account", "matched_categories": ["Account"], "confidence": "Low", "reason": "账号问题，置信度较低"},
            "expected_category": "Unknown",
            "expected_queue": "Technical Support",
            "manual": True,
            "expected_route": "prepare_manual_review",
        },
        {
            "title": "Unknown + High",
            "message": "我想咨询企业合作事宜",
            "classification": {"category": "Unknown", "matched_categories": [], "confidence": "High", "reason": "不属于现有业务类别"},
            "expected_category": "Unknown",
            "expected_queue": "Technical Support",
            "manual": True,
            "expected_route": "prepare_manual_review",
        },
        {
            "title": "Multiple + High",
            "message": "我无法登录账号，而且订单付款后未发货",
            "classification": {"category": "Multiple", "matched_categories": ["Account", "Order"], "confidence": "High", "reason": "同时涉及账号和订单问题"},
            "expected_category": "Multiple",
            "expected_queue": "Technical Support",
            "manual": True,
            "expected_route": "prepare_manual_review",
        },
    ]

    passed = 0
    with TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        for index, case in enumerate(test_cases, 1):
            checkpoint_path = root / f"case_{index}_checkpoints.sqlite"
            store_path = root / f"case_{index}_store.sqlite"
            with open_project_resources(checkpoint_path, store_path) as (graph, _store):
                initial = make_initial_state(
                    f"MOCK-{index}", f"CUSTOMER-{index}", case["message"]
                )
                first_result = invoke_with_mock_classification(
                    graph, initial, classification=case["classification"]
                )

                if case["manual"]:
                    if "__interrupt__" not in first_result:
                        raise AssertionError(f"{case['title']}: expected interrupt")
                    snapshot = graph.get_state(ticket_config(initial["ticket_id"]))
                    if snapshot.values.get("ticket_status") != "pending_manual_review":
                        raise AssertionError(f"{case['title']}: pending status not checkpointed")
                    result = complete_manual_review(
                        graph, initial["ticket_id"], initial["customer_id"]
                    )
                else:
                    result = first_result

                expected_steps = [
                    "validate_ticket",
                    "load_customer_context",
                    "classify_ticket",
                    "assess_priority",
                    case["expected_route"],
                ]

                if case["manual"]:
                    expected_steps.append("request_manual_review")

                expected_steps.extend([
                    "finalize_ticket",
                    "save_customer_context",
                ])
                if result["category"] != case["expected_category"]:
                    raise AssertionError(f"{case['title']}: category mismatch")
                if result["assigned_queue"] != case["expected_queue"]:
                    raise AssertionError(f"{case['title']}: queue mismatch")
                if result["ticket_status"] != ("manually_routed" if case["manual"] else "routed"):
                    raise AssertionError(f"{case['title']}: status mismatch")
                if result["processing_steps"] != expected_steps:
                    raise AssertionError(
                        f"{case['title']}: steps mismatch: {result['processing_steps']}"
                    )
                passed += 1
                print(f"PASS {index}: {case['title']}")

    print(f"置信度与路由集成测试：{passed}/{len(test_cases)} 通过")


def run_classification_failure_integration_tests() -> None:
    cases = [
        ("API 调用异常", "api_error", "ConnectionError"),
        ("非法 JSON 响应", "invalid_json", "JSONDecodeError"),
        ("业务校验失败", "invalid_category", "ValueError"),
    ]
    passed = 0
    with TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        for index, (title, failure, expected_error) in enumerate(cases, 1):
            with open_project_resources(
                root / f"failure_{index}_checkpoints.sqlite",
                root / f"failure_{index}_store.sqlite",
            ) as (graph, _store):
                initial = make_initial_state(
                    f"ERROR-{index}", f"CUSTOMER-ERROR-{index}", "我登录账号时提示密码错误"
                )
                first_result = invoke_with_mock_classification(
                    graph, initial, failure=failure
                )
                if "__interrupt__" not in first_result:
                    raise AssertionError(f"{title}: expected interrupt")
                result = complete_manual_review(
                    graph, initial["ticket_id"], initial["customer_id"]
                )
                if result["classification_error"] != expected_error:
                    raise AssertionError(f"{title}: wrong error type")
                if result["ticket_status"] != "manually_routed":
                    raise AssertionError(f"{title}: wrong final status")
                if result["assigned_queue"] != "Technical Support":
                    raise AssertionError(f"{title}: wrong reviewed queue")
                passed += 1
                print(f"PASS {index}: {title}")
    print(f"分类异常与人工审核集成测试：{passed}/{len(cases)} 通过")


def run_sqlite_recovery_and_store_tests() -> None:
    """Close and reopen both SQLite files between pause and resume."""
    with TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        checkpoint_path = root / "recovery_checkpoints.sqlite"
        store_path = root / "recovery_store.sqlite"
        ticket_id = "RECOVERY-001"
        customer_id = "CUSTOMER-RECOVERY-001"

        # Process A: start a ticket and pause at manual review.
        with open_project_resources(checkpoint_path, store_path) as (graph, _store):
            initial = make_initial_state(
                ticket_id, customer_id, "我无法确定应该归入哪个支持队列"
            )
            paused = invoke_with_mock_classification(
                graph,
                initial,
                classification={
                    "category": "Unknown",
                    "matched_categories": [],
                    "confidence": "High",
                    "reason": "需要人工确认",
                },
            )
            if "__interrupt__" not in paused:
                raise AssertionError("工单没有按预期暂停")
            snapshot = graph.get_state(ticket_config(ticket_id))
            if snapshot.values.get("ticket_status") != "pending_manual_review":
                raise AssertionError("SQLite 中没有保存待审核状态")

        # Process B: create new SQLite connections, restore and resume.
        with open_project_resources(checkpoint_path, store_path) as (graph, _store):
            snapshot = graph.get_state(ticket_config(ticket_id))
            if not snapshot.next:
                raise AssertionError("重新打开 SQLite 后没有找到待恢复任务")
            result = complete_manual_review(graph, ticket_id, customer_id)
            if result["ticket_status"] != "manually_routed":
                raise AssertionError("恢复后的工单状态错误")

        # Process C: reopen Store again and access it from a different Thread.
        with open_project_resources(checkpoint_path, store_path) as (graph, store):
            item = store.get(customer_namespace(customer_id), "latest_ticket")
            if item is None or item.value["ticket_id"] != ticket_id:
                raise AssertionError("Store 关闭并重开后没有保留已完成工单上下文")

            next_ticket = make_initial_state(
                "RECOVERY-002", customer_id, "这是同一客户提交的新工单"
            )
            next_result = invoke_with_mock_classification(
                graph,
                next_ticket,
                classification={
                    "category": "Account",
                    "matched_categories": ["Account"],
                    "confidence": "High",
                    "reason": "账号问题",
                },
            )
            if next_result.get("customer_context", {}).get("ticket_id") != ticket_id:
                raise AssertionError("新 Thread 没有读取到同一客户的历史上下文")

    print("PASS: SQLite 关闭并重开后恢复人工审核工单")
    print("PASS: Store 关闭并重开后保留客户上下文")
    print("PASS: 同一客户的不同 Thread 共享 Store 上下文")


def run_invalid_ticket_test() -> None:
    cases = [
        ("INVALID-001", "CUSTOMER-INVALID", "", "空工单内容"),
        ("INVALID-002", "", "我无法登录账号", "缺少 customer_id"),
    ]
    with TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        for ticket_id, customer_id, message, title in cases:
            with open_project_resources(
                root / f"{ticket_id}_checkpoints.sqlite",
                root / f"{ticket_id}_store.sqlite",
            ) as (graph, _store):
                initial = make_initial_state(ticket_id, customer_id, message)
                result = graph.invoke(
                    initial,
                    config=ticket_config(initial["ticket_id"]),
                    context=TicketContext(customer_id=customer_id),
                )
                if result["ticket_status"] != "invalid":
                    raise AssertionError(f"{title} 没有被判定为 invalid")
                if "load_customer_context" in result["processing_steps"]:
                    raise AssertionError(f"{title} 不应读取客户上下文")
                print(f"PASS: {title}")
    print("无效工单与必填字段验证通过")


# ============================================================
# 8. Production entry points
# ============================================================

def run_live_ticket(ticket_id: str, customer_id: str, user_message: str):
    """Start a real ticket against the persistent project databases."""
    with open_production_graph() as (graph, _store):
        result = start_ticket(graph, ticket_id, customer_id, user_message)
        if "__interrupt__" in result:
            print("\n工单已暂停，等待人工审核。Interrupt 内容：")
            for item in result["__interrupt__"]:
                print(item.value)
            return "pending_manual_review"
        print(result["result"])
        return result


def resume_live_ticket(ticket_id: str, customer_id: str, selected_queue: str,
                       reviewer: str, review_note: str):
    """Resume an existing pending ticket using its persistent thread_id."""
    review_result = {
        "selected_queue": selected_queue,
        "reviewer": reviewer,
        "review_note": review_note,
    }
    with open_production_graph() as (graph, _store):
        result = resume_ticket(graph, ticket_id, customer_id, review_result)
        print(result["result"])
        return result


def initialize_production_databases() -> None:
    """Create the two project databases without writing business records."""
    with open_production_graph() as (graph, _store):
        graph.get_state(ticket_config("__day31_schema_init__"))
    print("项目 SQLite 数据库已初始化：")
    print(f"  Checkpoint: {CHECKPOINT_DB_PATH}")
    print(f"  Store:      {STORE_DB_PATH}")


def main() -> None:
    print("=" * 60)
    print("Day31：工单项目 Checkpoint + Interrupt + SQLite + Store 集成测试")
    print("=" * 60)
    print("测试使用临时 SQLite 文件，不会修改 runtime-data 中的实验数据库。")

    run_confidence_gate_tests()
    run_confidence_routing_integration_tests()
    run_classification_failure_integration_tests()
    run_sqlite_recovery_and_store_tests()
    run_invalid_ticket_test()
    initialize_production_databases()

    print("\n所有 Day31 自动化集成测试通过。")
    print("\n实际处理工单时调用 run_live_ticket(...)；人工审核后调用 resume_live_ticket(...)。")


if __name__ == "__main__":
    main()
