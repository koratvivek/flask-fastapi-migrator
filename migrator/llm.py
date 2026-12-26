"""Model calls for analyze, translate, and repair. The validator never imports this."""

from __future__ import annotations

import os
import re
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel, Field

load_dotenv()


class Construct(BaseModel):
    kind: str = Field(description="Construct family, e.g. route, request_args, jsonify, send_file, session")
    name: str = Field(description="Concrete symbol or path, e.g. @app.route, request.args, /notes")
    detail: str = Field(description="Short description of how the construct is used in this file")
    lineno: int | None = Field(default=None, description="1-based line number if known")


class AnalyzeResult(BaseModel):
    constructs: list[Construct] = Field(default_factory=list)


ANALYZE_SYSTEM = """You inspect a Python module from a Flask app.
Return every Flask-specific construct that a FastAPI migration must handle.
Use concrete names such as @app.route, request.args, jsonify, send_file, session,
request.get_json, abort, errorhandler, Flask(__name__).
If the file has no Flask constructs, return an empty list.
"""

TRANSLATE_SYSTEM = """You migrate one Python module from Flask to FastAPI.
Return the complete migrated file, not a patch.
Follow the retrieved rules. Keep shared helper modules working.
Do not leave Flask imports in a file that used Flask.
If the file has no Flask constructs, return it unchanged except for import paths if needed.
Output only Python source. No markdown fences.
"""

REPAIR_SYSTEM = """You repair a FastAPI migration that failed deterministic checks.
You get the current file, the validator traceback, and the same retrieved rules.
Return the complete repaired file, not a patch.
Fix the failure named in the traceback. Do not invent unrelated refactors.
Output only Python source. No markdown fences.
"""


def analyze_constructs(source: str, filepath: str) -> list[dict[str, Any]]:
    model = _chat_model().with_structured_output(AnalyzeResult)
    result = model.invoke(
        [
            {"role": "system", "content": ANALYZE_SYSTEM},
            {
                "role": "user",
                "content": f"File: {filepath}\n\n```python\n{source}\n```",
            },
        ]
    )
    if isinstance(result, AnalyzeResult):
        parsed = result
    else:
        parsed = AnalyzeResult.model_validate(result)
    return [item.model_dump() for item in parsed.constructs]


def translate_file(source: str, filepath: str, rules: list[dict[str, Any]]) -> str:
    model = _chat_model()
    response = model.invoke(
        [
            {"role": "system", "content": TRANSLATE_SYSTEM},
            {
                "role": "user",
                "content": _translate_prompt(source, filepath, rules),
            },
        ]
    )
    return extract_python(getattr(response, "content", str(response)))


def repair_file(
    current: str,
    filepath: str,
    errors: str,
    rules: list[dict[str, Any]],
    original: str,
) -> str:
    model = _chat_model()
    response = model.invoke(
        [
            {"role": "system", "content": REPAIR_SYSTEM},
            {
                "role": "user",
                "content": (
                    f"File: {filepath}\n\n"
                    f"Original Flask source:\n```python\n{original}\n```\n\n"
                    f"Current migrated source:\n```python\n{current}\n```\n\n"
                    f"Validator traceback:\n```\n{errors}\n```\n\n"
                    f"Retrieved rules:\n{_format_rules(rules)}"
                ),
            },
        ]
    )
    return extract_python(getattr(response, "content", str(response)))


def extract_python(text: str) -> str:
    stripped = text.strip()
    fence = re.search(r"```(?:python)?\n(.*?)```", stripped, flags=re.DOTALL)
    if fence:
        stripped = fence.group(1).strip()
    if not stripped.endswith("\n"):
        stripped += "\n"
    return stripped


def _translate_prompt(source: str, filepath: str, rules: list[dict[str, Any]]) -> str:
    return (
        f"File: {filepath}\n\n"
        f"Original source:\n```python\n{source}\n```\n\n"
        f"Retrieved rules:\n{_format_rules(rules)}"
    )


def _format_rules(rules: list[dict[str, Any]]) -> str:
    if not rules:
        return "(no rules retrieved)"
    blocks = []
    for rule in rules:
        score = rule.get("score", 0)
        source = rule.get("source", "")
        blocks.append(f"[{source} score={score}]\n{rule.get('text', '')}")
    return "\n\n".join(blocks)


def _chat_model():
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Copy .env.example to .env and add a key, "
            "or export OPENAI_API_KEY before running migrate."
        )
    from langchain_openai import ChatOpenAI

    kwargs: dict[str, Any] = {
        "model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
        "temperature": 0,
        "api_key": api_key,
    }
    base_url = os.environ.get("OPENAI_BASE_URL")
    if base_url:
        kwargs["base_url"] = base_url
    return ChatOpenAI(**kwargs)
