"""JSON command-line interface: gridform assess input.json --output result.json."""
import argparse
import json
from pathlib import Path
from pydantic import ValidationError
from .models import StudyInput
from .engine import assess

def main():
    parser = argparse.ArgumentParser(description="Preliminary LV connection assessment")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("assess")
    run.add_argument("input", type=Path)
    run.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        study = StudyInput.model_validate_json(args.input.read_text())
        result = assess(study)
    except (ValidationError, ValueError, OSError) as exc:
        result = {"schema_version": "1.0", "status": "error", "error": str(exc), "summary": {"robustness": "indeterminate"}}
    rendered = json.dumps(result, indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered)
    else:
        print(rendered, end="")
    return 0 if result["status"] == "ok" else 2

if __name__ == "__main__":
    raise SystemExit(main())
