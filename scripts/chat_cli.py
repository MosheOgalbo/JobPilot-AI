"""One-shot chat against the configured model.

``python -m scripts.chat_cli --model offline:demo`` answers without a key.
The offline reply is labelled not AI.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from pydantic import ValidationError

from app.config_check import format_validation_error
from app.llm.factory import create_model
from app.settings import get_settings


def main(argv: list[str] | None = None) -> int:
    """Parse args, build one model, print the reply text."""
    parser = argparse.ArgumentParser(description="Send one message through the JobPilot model factory.")
    parser.add_argument("message", nargs="?", default="שלום", help="User text. Default is a short greeting.")
    parser.add_argument("--model", default=None, help="Override MODEL_NAME for this process, for example offline:demo.")
    args = parser.parse_args(argv)
    try:
        settings = get_settings()
    except ValidationError as exc:
        print(format_validation_error(exc))
        return 1
    # דגל אחד מחליף את שם המודל בלי לגעת בקובץ
    if args.model:
        settings = settings.model_copy(update={"model_name": args.model})
    model = create_model(settings, "main")
    result = model.invoke(args.message)
    print(_visible(result))
    return 0


def _visible(result: Any) -> str:
    """Take plain text from a chat result."""
    content = getattr(result, "content", result)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "".join(parts)
    return str(content)


if __name__ == "__main__":
    sys.exit(main())
