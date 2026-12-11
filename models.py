import os

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model

load_dotenv()

# Local, file-based tracing (a stand-in for LangSmith). Set LOCAL_TRACING=true in .env.
if os.getenv("LOCAL_TRACING", "").strip().lower() in {"1", "true", "yes"}:
    from harness.tracing import enable_local_tracing

    enable_local_tracing()

# The single place a model is named. Change this line to switch models.
model = init_chat_model("openai:gpt-5.6-sol")
