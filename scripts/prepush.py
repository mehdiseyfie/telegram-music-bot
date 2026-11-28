#!/usr/bin/env python3
"""Pre-push hook. Installed by `make install`.

Runs the checks that are cheap enough to wait for, so CI failures are about
things a laptop genuinely cannot catch.
"""

import subprocess
import sys

CHECKS = [
    ("lint", ["poetry", "run", "ruff", "check", "."]),
    ("format", ["poetry", "run", "ruff", "format", "--check", "."]),
    ("types", ["poetry", "run", "mypy", "app", "cli"]),
    ("migrations", ["poetry", "run", "python", "scripts/check_migrations.py"]),
]


def main() -> int:
    failed = []
    for name, command in CHECKS:
        print(f"pre-push: {name}")
        if subprocess.run(command).returncode != 0:
            failed.append(name)

    if failed:
        print(f"\npre-push failed: {', '.join(failed)}")
        print("Push anyway with --no-verify if you know what you are doing.")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
