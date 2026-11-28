#!/usr/bin/env python3
"""Fail when the migration history is not a single line.

Two branches that each add a migration produce two heads, and `alembic upgrade
head` then refuses to run. Catching it here means finding out at push time
instead of at deploy time.
"""

import sys
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    script = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini")))
    heads = script.get_heads()

    if len(heads) > 1:
        print(f"ERROR: the migration tree has {len(heads)} heads: {', '.join(heads)}")
        print("Merge them with: alembic merge -m 'merge heads' " + " ".join(heads))
        return 1

    revisions = list(script.walk_revisions())
    seen: dict[str, str] = {}
    for revision in revisions:
        if revision.revision in seen:
            print(f"ERROR: duplicate revision id {revision.revision}")
            return 1
        seen[revision.revision] = revision.doc

    print(f"migration tree OK ({len(revisions)} revisions, head: {heads[0] if heads else 'none'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
