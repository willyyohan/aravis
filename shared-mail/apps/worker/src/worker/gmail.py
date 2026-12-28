import json
from typing import Any

from mistralai.workflows.plugins.mistralai.connectors import connector

gmail = connector("gmail")


def tool_data(result: Any) -> dict[str, Any]:
    if not isinstance(result, dict):
        raise TypeError("Réponse Gmail inattendue")
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        return structured
    content = result.get("content")
    if isinstance(content, list):
        for item in content:
            if not isinstance(item, dict) or item.get("type") != "text":
                continue
            text = item.get("text")
            if isinstance(text, str):
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    return parsed
    if "content" not in result:
        return result
    raise ValueError("Réponse Gmail illisible")
