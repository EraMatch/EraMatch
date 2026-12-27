"""llm calls for bank questions.

uses services.llm_client when it is there, plain ollama until then.
"""
import json

from config import settings
from services.ollama import chat_completion


async def complete_json(task: str, prompt: str, schema: dict, organization_id: str | None = None) -> dict:
    """returns the parsed object, raises when the model is down or answers junk."""
    messages = [{"role": "user", "content": prompt}]
    try:
        from services.llm_client import complete
    except ImportError:
        model = settings.OLLAMA_QUESTION_IMPORT_MODEL or settings.OLLAMA_MODEL
        response = await chat_completion(messages, model=model, response_format="json")
        data = json.loads(response["content"])
    else:
        data = (await complete(task, messages, schema=schema, organization_id=organization_id)).data
    if not isinstance(data, dict):
        raise ValueError("model did not return a json object")
    return data
