"""llm calls for bank questions."""
from services import llm_client


async def complete_json(task: str, prompt: str, schema: dict, organization_id: str | None = None) -> dict:
    """returns the parsed object, raises when the model is down or answers junk."""
    messages = [{"role": "user", "content": prompt}]
    data = (await llm_client.complete(task, messages, schema=schema, organization_id=organization_id)).data
    if not isinstance(data, dict):
        raise ValueError("model did not return a json object")
    return data
