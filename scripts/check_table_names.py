#!/usr/bin/env python3
"""Fail when a table name does not follow the project's convention.

Table names are lowercase and plural. It is a small thing, but renaming a table
after it ships costs a migration and a deploy window, so it is worth catching
before the model is merged.
"""

import importlib
import re
import sys
from pathlib import Path

# Runnable as `python scripts/check_table_names.py`, which puts `scripts/` on
# sys.path rather than the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import MODEL_MODULES
from app.core.database.base import SQLBase

NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def main() -> int:
    for module_path in MODEL_MODULES:
        importlib.import_module(module_path)

    problems = []
    for table_name in SQLBase.metadata.tables:
        bare_name = table_name.split(".")[-1]
        if not NAME_RE.match(bare_name):
            problems.append(f"{bare_name}: must be lower_snake_case")
        elif not bare_name.endswith("s"):
            problems.append(f"{bare_name}: table names are plural")

    if problems:
        for problem in problems:
            print(f"ERROR: {problem}")
        return 1

    print(f"table names OK ({len(SQLBase.metadata.tables)} tables)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
