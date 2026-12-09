
import asyncio
import os

from dotenv import load_dotenv
from openai import AsyncOpenAI
from agents import (
    Agent,
    Runner,
    OpenAIChatCompletionsModel,
    handoff,
    set_tracing_disabled,
)


load_dotenv()

API_KEY = os.getenv("OPENAI_AGENTS_API_KEY")
BASE_URL = os.getenv("OPENAI_AGENTS_BASE_URL")
MODEL = os.getenv("OPENAI_AGENTS_MODEL")

if not API_KEY or not BASE_URL or not MODEL:
    raise ValueError("Missing OpenAI Agents SDK environment variables")


set_tracing_disabled(True)

client = AsyncOpenAI(
    api_key=API_KEY,
    base_url=BASE_URL,
)

model = OpenAIChatCompletionsModel(
    model=MODEL,
    openai_client=client,
)


# 1. 定义专业 Agent
refund_agent = Agent(
    name="Refund Specialist",
    instructions=(
        "你是一名退款政策专家。"
        "负责回答用户关于退款条件、退款流程和退款规则的问题。"
        "请使用中文回答。"
    ),
    model=model,
)


# 2. 创建 Handoff 配置
refund_handoff = handoff(
    agent=refund_agent,
    tool_name_override="transfer_to_refund_specialist",
    tool_description_override=(
        "当用户询问退款政策、退款条件或退款流程时，"
        "将任务交给退款专家处理。"
    ),
)


# 3. 定义入口 Agent，并注册 Handoff
triage_agent = Agent(
    name="Triage Agent",
    instructions=(
        "你是一个任务分流助手。"
        "当用户询问退款政策、退款条件或退款流程时，"
        "必须将任务交给退款专家处理。"
        "不要自行回答退款政策问题。"
        "其他一般问题由你自己回答。"
        "请使用中文。"
    ),
    model=model,
    handoffs=[refund_handoff],
)


async def main():
    result = await Runner.run(
        triage_agent,
        input="如果商品已经拆封，但是没有使用，还可以申请退款吗？",
    )

    print("\nFinal output:")
    print(result.final_output)

    print("\nLast agent:")
    print(result.last_agent.name)

    print("\nRunResult new_items:")

    for index, item in enumerate(result.new_items, start=1):
        print(f"\nItem {index}:")
        print("Type:", type(item).__name__)
        print(item)


if __name__ == "__main__":
    asyncio.run(main())

