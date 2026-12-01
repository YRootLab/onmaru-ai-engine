"""Fail-closed guard for the unfinished nightly evaluation path."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--status", type=Path, required=True)
    args = parser.parse_args()
    secret = os.environ.get("ONMARU_SECRET_GEMINI_API_KEY_CURRENT", "").strip()
    status = "MISSING_REQUIRED_SECRET" if not secret else "RUNTIME_NOT_CONFIGURED"
    code = 2 if status == "MISSING_REQUIRED_SECRET" else 3
    args.status.parent.mkdir(parents=True, exist_ok=True)
    args.status.write_text(
        json.dumps({"schemaVersion": "nightly-diagnostic.v1", "status": status}) + "\n",
        encoding="utf-8",
    )
    print(status)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
