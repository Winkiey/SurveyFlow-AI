"""Fallback CLI entry: `python -m surveyflow` starts the backend.

The full CLI lives in cli/ (separate package); this only guarantees the
console-script target exists until integration wires cli.main:app.
"""
from __future__ import annotations

import sys


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] in ("--help", "-h", "help"):
        print("SurveyFlow AI\n  python -m surveyflow serve   启动后端 (127.0.0.1:8000)\n"
              "  合成数据明确标识 source=synthetic；不向未授权问卷提交。")
        return
    from backend.app.main import main as serve
    serve()


if __name__ == "__main__":
    main()
