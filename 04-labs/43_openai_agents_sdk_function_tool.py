
import asyncio
import json
import os

from dotenv import load_dotenv
from openai import AsyncOpenAI
from agents import (
    Agent,
    Runner,
    OpenAIChatCompletionsModel,
    function_tool,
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


# 1. 定义 Function Tool
@function_tool
def get_order_status(order_id: str) -> str:
    """查询订单状态。

    Args:
        order_id: 需要查询的订单编号。
    """
    print(f"[Tool] 正在查询订单：{order_id}")

    orders = {
        "A1001": "订单已发货，预计明天送达。",
        "A1002": "订单正在处理中。",
    }

    return orders.get(order_id, "没有找到该订单。")


# 2. 检查 SDK 包装后的工具信息
print("Tool name:")
print(get_order_status.name)

print("\nTool description:")
print(get_order_status.description)

print("\nTool parameter schema:")
print(json.dumps(
    get_order_status.params_json_schema,
    ensure_ascii=False,
    indent=2,
))


# 3. 注册工具到 Agent
agent = Agent(
    name="Order Assistant",
    instructions=(
        "你是一个订单查询助手。"
        "当用户询问订单状态时，必须调用 get_order_status 工具。"
        "只能根据工具实际返回的结果回答，不得编造订单状态。"
    ),
    model=model,
    tools=[get_order_status],
)


async def main():
    # 4. 通过 Runner 执行 Agent
    result = await Runner.run(
        agent,
        input="请帮我查询订单 A1001 的状态。",
    )

    print("\nFinal output:")
    print(result.final_output)

    # 5. 检查本次 Run 产生的结构化运行项
    print("\nRunResult new_items:")

    for index, item in enumerate(result.new_items, start=1):
        print(f"\nItem {index}:")
        print("Type:", type(item).__name__)
        print(item)


if __name__ == "__main__":
    asyncio.run(main())
