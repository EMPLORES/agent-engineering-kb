
import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv
from openai import AsyncOpenAI

from agents import (
    Agent,
    Runner,
    SQLiteSession,
    OpenAIChatCompletionsModel,
    set_tracing_disabled,
)


# 1. 环境配置
load_dotenv()

API_KEY = os.getenv("OPENAI_AGENTS_API_KEY")
BASE_URL = os.getenv("OPENAI_AGENTS_BASE_URL")
MODEL = os.getenv("OPENAI_AGENTS_MODEL")

if not API_KEY or not BASE_URL or not MODEL:
    raise ValueError("Missing OpenAI Agents SDK environment configuration")

set_tracing_disabled(True)

client = AsyncOpenAI(
    api_key=API_KEY,
    base_url=BASE_URL,
)

model = OpenAIChatCompletionsModel(
    model=MODEL,
    openai_client=client,
)


async def main():
    # 2. 创建 Agent
    agent = Agent(
        name="Session Assistant",
        instructions=(
            "优先依据当前会话中的对话历史回答问题。"
            "如果历史中没有相关信息，明确说明不知道，不要编造。"
        ),
        model=model,
    )

    # 3. 创建 SQLite Session
    Path("runtime-data").mkdir(parents=True, exist_ok=True)

    db_path = "runtime-data/experiment47_sessions.sqlite"
    session_id = "day35_session_demo"

    session = SQLiteSession(
        session_id=session_id,
        db_path=db_path,
    )

    # 清理上次实验留下的历史
    await session.clear_session()

    # 4. 第一次运行：提供一个需要记住的信息
    print("\n========== FIRST RUN ==========")

    result1 = await Runner.run(
        agent,
        input="请记住：本次测试订单号是 A1001。只回复“已记录”。",
        session=session,
    )

    print("Agent:", result1.final_output)

    items1 = await session.get_items()
    print("Session items after first run:", len(items1))

    # 5. 关闭当前 Session 实例
    session.close()

    # 6. 使用相同数据库和 Session ID 创建新实例
    print("\n========== REOPEN SESSION ==========")

    session = SQLiteSession(
        session_id=session_id,
        db_path=db_path,
    )

    items2 = await session.get_items()
    print("Restored session items:", len(items2))

    # 7. 第二次运行：不重复提供订单号
    print("\n========== SECOND RUN ==========")

    result2 = await Runner.run(
        agent,
        input="我刚才告诉你的订单号是什么？只回答订单号。",
        session=session,
    )

    print("Agent:", result2.final_output)

    items3 = await session.get_items()
    print("Session items after second run:", len(items3))

    session.close()


if __name__ == "__main__":
    asyncio.run(main())
