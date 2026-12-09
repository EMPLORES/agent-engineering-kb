
import asyncio
import os
from dataclasses import dataclass, replace

from dotenv import load_dotenv

from agents import (
    Agent,
    Runner,
    handoff,
    set_tracing_disabled,
    OpenAIChatCompletionsModel,
)
from agents.handoffs import HandoffInputData
from openai import AsyncOpenAI

from agents import RunConfig
from agents.handoffs.history import default_handoff_history_mapper
from pprint import pformat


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
# 2. History inspection
# ==========================================

def describe_items(name, items):
    print(f"\n--- {name} ---")

    if items is None:
        print("None")
        return

    for index, item in enumerate(items):
        print(
            f"[{index}] "
            f"{type(item).__name__}: "
            f"{str(item)[:500]}"
        )


# ==========================================
# 3. Input filter
# ==========================================

def inspect_and_filter_history(
    data: HandoffInputData,
) -> HandoffInputData:

    print("\n========== HandoffInputData ==========")

    print("\nInput history:")
    print(str(data.input_history)[:2000])

    describe_items("Pre-handoff items", data.pre_handoff_items)
    describe_items("New items", data.new_items)
    describe_items("Existing input items", data.input_items)

    # 不向目标 Agent 转发当前回合产生的运行项
    filtered_data = replace(
        data,
        input_items=(),
    )

    print("\nFilter applied:")
    print("Original new_items count:", len(data.new_items))
    print("Filtered input_items count:", len(filtered_data.input_items))
    print("Original new_items are preserved:", len(filtered_data.new_items))

    print("======================================\n")

    return filtered_data


# ==========================================
# 4. Target Agent
# ==========================================

refund_agent = Agent(
    name="Refund Specialist",
    instructions="""
You are a refund specialist.

You have received a handoff from the Triage Agent.

Explain what information you can identify from the
conversation currently available to you.

Do not invent missing order information.

Respond in Chinese.
""",
    model=model,
)


# ==========================================
# 5. Configure Handoff
# ==========================================

refund_handoff = handoff(
    agent=refund_agent,
    input_filter=inspect_and_filter_history,
    tool_name_override="transfer_to_refund_specialist",
    tool_description_override=(
        "Transfer the request to the Refund Specialist."
    ),
)


# ==========================================
# 6. Triage Agent
# ==========================================

triage_agent = Agent(
    name="Triage Agent",
    instructions="""
You are a customer support triage agent.

The user will provide a customer request.

Your task:
1. Identify the customer's request.
2. Briefly acknowledge the request.
3. Transfer the request to Refund Specialist.

You must use the available handoff.
Do not solve the refund request yourself.
""",
    handoffs=[refund_handoff],
    model=model,
)


#  场景B：嵌套历史映射
def inspect_nested_transcript(transcript):
    """
    自定义观察器：
    打印 SDK 交给 history mapper 的交接历史，
    然后调用 SDK 默认 mapper，保持默认嵌套格式。
    """
    print("\n========== Handoff History Mapper ==========")

    print("\nTranscript received by mapper:")
    print(pformat(transcript, width=100, sort_dicts=False))

    mapped_history = default_handoff_history_mapper(transcript)

    print("\nMapped nested history:")
    print(pformat(mapped_history, width=100, sort_dicts=False))

    print("============================================")

    return mapped_history


async def run_nested_scenario(nest_enabled: bool):
    scenario_name = (
        "NESTING ENABLED"
        if nest_enabled
        else "NESTING DISABLED"
    )

    print(f"\n\n========== {scenario_name} ==========")

    after_sales_agent = Agent(
        name="After-sales Specialist",
        instructions="""
你是售后专员。

你需要根据收到的对话历史，了解客户的问题和前面 Agent 已经处理的内容。

请回答：
1. 客户的订单号是什么？
2. 客户遇到了什么问题？
3. 客户申请的退款金额是多少？
4. 客户之前是否联系过客服小林？
5. 小林承诺了什么？

如果历史中没有相关信息，请明确说明没有看到，不要编造。

最后给出简短的售后处理意见。
""",
        model=model,
    )

    after_sales_handoff = handoff(
        agent=after_sales_agent,
        nest_handoff_history=nest_enabled,
        tool_name_override="transfer_to_after_sales",
        tool_description_override=(
            "将已经完成退款初步处理的客户转交给售后专员。"
        ),
    )

    refund_specialist = Agent(
        name="Refund Specialist",
        instructions="""
你是退款专员。

你需要根据客户的请求进行退款初步处理。

客户信息：
- 订单号：A1001
- 问题：商品损坏
- 申请金额：99元
- 客户此前联系过客服小林，小林承诺周五回复。

请先输出一条简短的处理说明，明确复述你已经了解到的客户信息。

随后，必须使用 handoff 将客户转交给 After-sales Specialist，
让售后专员继续处理。
""",
        handoffs=[after_sales_handoff],
        model=model,
    )

    refund_handoff = handoff(
        agent=refund_specialist,
        tool_name_override="transfer_to_refund",
        tool_description_override=(
            "将商品损坏并申请退款的客户转交给退款专员。"
        ),
    )

    triage_agent = Agent(
        name="Triage Agent",
        instructions="""
你是客户服务分流 Agent。

当客户提出商品损坏和退款请求时，
必须将客户转交给 Refund Specialist。

不要自行处理退款。
""",
        handoffs=[refund_handoff],
        model=model,
    )

    run_config = RunConfig(
        handoff_history_mapper=inspect_nested_transcript,
    )

    result = await Runner.run(
        triage_agent,
        input=(
            "我的订单 A1001 商品损坏了，"
            "我希望申请退款 99 元。"
            "我之前联系过客服小林，"
            "他承诺周五回复我。"
        ),
        run_config=run_config,
    )

    print("\n========== Final Result ==========")

    print("\nFinal output:")
    print(result.final_output)

    print("\nLast agent:")
    print(result.last_agent.name)

    print("\nRun items:")
    for item in result.new_items:
        print(type(item).__name__)

    print("==================================")


async def run_nested_comparison():
    # 场景一：不启用历史嵌套
    await run_nested_scenario(False)

    # 场景二：启用历史嵌套
    await run_nested_scenario(True)



# ==========================================
# 7. Run
# ==========================================

async def main():

    result = await Runner.run(
        triage_agent,
        input=(
            "我的订单 A1001 商品损坏了，"
            "我希望申请退款 99 元。"
        ),
    )

    print("\n========== Final Result ==========")
    print("Final output:")
    print(result.final_output)

    print("\nLast agent:")
    print(result.last_agent.name)

    print("\nRun items:")
    for item in result.new_items:
        print(type(item).__name__)

    print("==================================")


if __name__ == "__main__":
    asyncio.run(run_nested_comparison())
