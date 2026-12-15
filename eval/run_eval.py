"""Measure score ranges, ranking and run-to-run variation on bundled synthetic resumes."""

import argparse
import json
import logging
import statistics
from pathlib import Path

from werkzeug.datastructures import FileStorage

from app.config import Config
from app.services.chains import Reviewer, create_gemini_model, create_model
from app.services.parser import parse_upload
from app.services.report import assemble_report

ROOT = Path(__file__).resolve().parent
JD = "SAMPLE job description: Python and SQL required."


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("live", "rules"), default="live")
    parser.add_argument("--runs", type=int, choices=(1, 3), default=1)
    parser.add_argument(
        "--request-spacing", type=float, default=10.0, help="Seconds before each provider attempt"
    )
    args = parser.parse_args()
    if not 0 <= args.request_spacing <= 180:
        parser.error("--request-spacing must be between 0 and 180 seconds")
    config = Config.provider()
    reviewer = None
    if args.mode == "live":
        if not config["GROQ_API_KEY"] and not config["GEMINI_API_KEY"]:
            print(
                "LIVE NOT RUN: GROQ_API_KEY and GEMINI_API_KEY are not configured. "
                "No provider calls were made."
            )
            return 2
        logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s %(message)s")
        logging.getLogger("app.services.chains").setLevel(logging.INFO)
        reviewer = Reviewer(
            (
                create_model(str(config["GROQ_API_KEY"]), str(config["OPENAI_CHAT_MODEL"]))
                if config["GROQ_API_KEY"]
                else None
            ),
            gemini_model=(
                create_gemini_model(str(config["GEMINI_API_KEY"]), str(config["GEMINI_CHAT_MODEL"]))
                if config["GEMINI_API_KEY"]
                else None
            ),
            request_spacing=args.request_spacing,
        )
    else:
        print(
            "RULES ONLY: no provider was used. Results do not measure live AI quality or variance."
        )
    expected = json.loads((ROOT / "expected.json").read_text(encoding="utf-8"))
    fixtures = {path.name: path for path in (ROOT / "samples").glob("SAMPLE_resume_*")}
    if fixtures.keys() != expected.keys():
        print("FAILED: fixtures and expected.json labels must match exactly.")
        return 1
    groups: dict[str, list[list[int]]] = {"strong": [], "weak": []}
    range_pass = flags = partial = 0
    for name, path in sorted(fixtures.items()):
        expected_fixture = expected[name]
        with path.open("rb") as stream:
            document = parse_upload(FileStorage(stream, name), Config.MAX_UPLOAD)
        values = []
        for _ in range(args.runs):
            record = assemble_report(document, JD, analyzer=reviewer)
            values.append(record.report.overall)
            partial += record.mode == "partial"
        groups[expected_fixture["label"]].append(values)
        in_range = sum(
            expected_fixture["min"] <= score <= expected_fixture["max"] for score in values
        )
        range_pass += in_range
        sd = statistics.pstdev(values) if args.runs == 3 else None
        flags += sd is not None and sd > 5
        variance = "NOT RUN" if sd is None else f"{sd:.2f}{' FLAG > 5' if sd > 5 else ''}"
        print(
            f"{name} {expected_fixture['label']} scores={values} range_pass={in_range}/{args.runs} SD={variance}",
            flush=True,
        )
    wins = sum(
        strong[i] > weak[i]
        for strong in groups["strong"]
        for weak in groups["weak"]
        for i in range(args.runs)
    )
    pairs = len(groups["strong"]) * len(groups["weak"]) * args.runs
    attempts = len(expected) * args.runs
    print(
        f"Range checks: {range_pass}/{attempts}; strong > weak pairs: {wins}/{pairs}; partial live reports: {partial}"
    )
    print(f"Variance flags: {flags}" if args.runs == 3 else "Variance: NOT RUN (use --runs 3)")
    return 0 if range_pass == attempts and wins == pairs and not flags and not partial else 1


if __name__ == "__main__":
    raise SystemExit(main())
