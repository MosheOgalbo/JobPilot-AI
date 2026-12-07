"""Validate configuration and print a table. Exit 1 when any row is an error.

The table never includes secret values. Warning and info rows are shown and
do not fail the process.
"""

from __future__ import annotations

import sys

from pydantic import ValidationError

from app.config_check import format_problem_table, format_validation_error, validate_settings_at_startup
from app.settings import get_settings


def main() -> int:
    """Run the same check the application will use before it starts."""
    try:
        # קוראים פעם אחת; משתנה סביבה גובר על קובץ .env
        settings = get_settings()
    except ValidationError as exc:
        print(format_validation_error(exc))
        return 1
    problems = validate_settings_at_startup(settings)
    print(format_problem_table(problems))
    if any(item.severity == "error" for item in problems):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
