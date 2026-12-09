
import asyncio
import os
from dataclasses import dataclass

from dotenv import load_dotenv
from pydantic import BaseModel

from agents import (
    Agent,
    Runner,
    RunContextWrapper,
    handoff,
    set_tracing_disabled,
)
from agents import OpenAIChatCompletionsModel
from openai import AsyncOpenAI


# ==========================================
# 1. Environment configuration
# ==========================================

load_dotenv()

API_KEY = os.getenv("OPENAI_AGENTS_API_KEY")
BASE_URL = os.getenv("OPENAI_AGENTS_BASE_URL")
MODEL = os.getenv("OPENAI_AGENTS_MODEL")

if not API_KEY or not BASE_URL or not MODEL:
    raise ValueError(
        "Missing environment variables: "
        "OPENAI_AGENTS_API_KEY, "
        "OPENAI_AGENTS_BASE_URL, "
        "OPENAI_AGENTS_MODEL"
    )

set_tracing_disabled(True)

client = AsyncOpenAI(
    api_key=API_KEY,
    base_url=BASE_URL,
)

model = OpenAIChatCompletionsModel(
    model=MODEL,
    openai_client=client,
)


# ==========================================
# 2. Structured Handoff input
# ==========================================

class RefundTask(BaseModel):
    order_id: str
    refund_reason: str
    requested_amount: int


# ==========================================
# 3. Application context
# ==========================================

@dataclass
class AppContext:
    refund_task: RefundTask | None = None


# ==========================================
# 4. Handoff callback
# ==========================================

def on_refund_handoff(
    ctx: RunContextWrapper[AppContext],
    input_data: RefundTask,
) -> None:
    print("\n========== Handoff Callback ==========")
    print("Structured input received:")
    print(input_data.model_dump())

    # Save the validated structured data into application context.
    ctx.context.refund_task = input_data

    print("Structured input saved to AppContext.")
    print("======================================\n")


# ==========================================
# 5. Refund Specialist
# ==========================================

def refund_instructions(
    ctx: RunContextWrapper[AppContext],
    agent: Agent[AppContext],
) -> str:
    task = ctx.context.refund_task

    if task is None:
        return (
            "You are a refund specialist. "
            "No structured refund task was provided."
        )

    return f"""
You are a refund specialist.

The following structured refund task was received:

Order ID: {task.order_id}
Refund reason: {task.refund_reason}
Requested amount: {task.requested_amount} CNY

Use this structured task data as the basis for your response.
Explain the next steps clearly in Chinese.
"""


refund_agent = Agent[AppContext](
    name="Refund Specialist",
    instructions=refund_instructions,
    model=model,
)


# ==========================================
# 6. Configure Handoff
# ==========================================

refund_handoff = handoff(
    agent=refund_agent,
    input_type=RefundTask,
    on_handoff=on_refund_handoff,
    tool_name_override="transfer_to_refund_specialist",
    tool_description_override=(
        "Transfer a refund request to the Refund Specialist. "
        "Provide the order ID, refund reason, and requested amount."
    ),
)


# ==========================================
# 7. Triage Agent
# ==========================================

triage_agent = Agent[AppContext](
    name="Triage Agent",
    instructions="""
You are a customer support triage agent.

Your responsibility is to identify the user's request.

When the user asks about a refund:
1. Extract the order ID.
2. Identify the refund reason.
3. Identify the requested refund amount.
4. Transfer the task to the Refund Specialist
   using the available handoff.
5. Provide all required structured fields.

Do not answer refund questions yourself.
You must use the refund handoff for refund requests.
""",
    handoffs=[refund_handoff],
    model=model,
)


# ==========================================
# 8. Run
# ==========================================

async def main():
    app_context = AppContext()

    result = await Runner.run(
        triage_agent,
        input=(
            "我的订单 A1001 商品损坏了，"
            "我希望申请退款 99 元。"
        ),
        context=app_context,
    )

    print("\n========== Final Result ==========")
    print("Final output:")
    print(result.final_output)

    print("\nLast agent:")
    print(result.last_agent.name)

    print("\nRun items:")
    for item in result.new_items:
        print(type(item).__name__)

    print("\nApplication context:")
    print(app_context.refund_task)

    print("==================================")


if __name__ == "__main__":
    asyncio.run(main())
