from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecosystem.evaluation_layer.benchmarks import TranscriptGradeRunner
from scripts.gate_refresh import refresh_transcript_gate_from_artifacts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Refresh the latest transcript quality gate.")
    parser.add_argument("--max-traces", type=int, default=8, help="Maximum recent chat traces to grade.")
    parser.add_argument(
        "--runtime-root",
        type=Path,
        default=None,
        help="Refresh the gate from an existing runtime artifact root instead of running a new grade.",
    )
    args = parser.parse_args(argv)

    if args.runtime_root is not None:
        result = refresh_transcript_gate_from_artifacts(args.runtime_root, max_traces=args.max_traces)
    else:
        result = TranscriptGradeRunner().run(max_traces=args.max_traces)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["overall_status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())