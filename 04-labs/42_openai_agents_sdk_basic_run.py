
import asyncio
import os

from dotenv import load_dotenv
from openai import AsyncOpenAI
from agents import (
    Agent,
    Runner,
    OpenAIChatCompletionsModel,
    set_tracing_disabled,
)


load_dotenv()

API_KEY = os.getenv("OPENAI_AGENTS_API_KEY")
BASE_URL = os.getenv("OPENAI_AGENTS_BASE_URL")
MODEL = os.getenv("OPENAI_AGENTS_MODEL")

if not API_KEY or not BASE_URL or not MODEL:
    raise ValueError("Missing OpenAI Agents SDK environment variables")


# Disable OpenAI tracing for this custom provider experiment.
set_tracing_disabled(True)

# Create a custom OpenAI-compatible client.
client = AsyncOpenAI(
    api_key=API_KEY,
    base_url=BASE_URL,
)

# Configure the model used by the Agent.
model = OpenAIChatCompletionsModel(
    model=MODEL,
    openai_client=client,
)

# Define an Agent.
agent = Agent(
    name="Basic Assistant",
    instructions="You are a helpful assistant. Answer in Chinese.",
    model=model,
)


async def main():
    # Execute the Agent.
    result = await Runner.run(
        agent,
        input="请用三句话解释什么是 AI Agent。",
    )

    # Inspect the result.
    print("Final output:")
    print(result.final_output)

    print("\nResult type:")
    print(type(result))

    print("\nResult attributes:")
    print(result.__dict__.keys())


if __name__ == "__main__":
    asyncio.run(main())
