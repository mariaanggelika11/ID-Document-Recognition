"""Export or check the public development OpenAPI contract without loading OCR models."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dataclasses import replace

from app.core.config import Settings
from app.main import create_app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "openapi.json")
    args = parser.parse_args()
    app = create_app(replace(Settings(), environment="development"))
    content = json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"
    if args.check:
        if not args.output.exists() or args.output.read_text() != content:
            raise SystemExit("OpenAPI contract differs; run backend/scripts/export_openapi.py and review changes.")
        print("OpenAPI contract matches the implementation.")
    else:
        args.output.write_text(content)
        print("Exported OpenAPI contract: " + str(args.output))


if __name__ == "__main__":
    main()
