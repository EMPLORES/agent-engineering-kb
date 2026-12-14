
import os

from dotenv import load_dotenv
from openai import AsyncOpenAI
from agents import OpenAIChatCompletionsModel, set_tracing_disabled


load_dotenv()

API_KEY = os.getenv("OPENAI_AGENTS_API_KEY")
BASE_URL = os.getenv("OPENAI_AGENTS_BASE_URL")
MODEL_NAME = os.getenv("OPENAI_AGENTS_MODEL")

if not API_KEY or not BASE_URL or not MODEL_NAME:
    raise ValueError(
        "Missing OpenAI Agents SDK environment variables: "
        "OPENAI_AGENTS_API_KEY, OPENAI_AGENTS_BASE_URL, "
        "OPENAI_AGENTS_MODEL"
    )


set_tracing_disabled(True)

client = AsyncOpenAI(
    api_key=API_KEY,
    base_url=BASE_URL,
)

model = OpenAIChatCompletionsModel(
    model=MODEL_NAME,
    openai_client=client,
)
