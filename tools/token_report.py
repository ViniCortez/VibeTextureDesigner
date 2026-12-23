"""Measure how many model tokens a texturing job used, separate from modeling work.

The agent marks the texturing phases while it works, then asks for a report. Only model
calls whose timestamps fall inside marked intervals are counted, so modeling done before,
between or after those intervals is left out (mark it under another label to measure it).

  python tools/token_report.py mark start  --label texturing
  python tools/token_report.py mark pause  --label texturing   # e.g. before fixing the mesh
  python tools/token_report.py mark resume --label texturing
  python tools/token_report.py mark stop   --label texturing
  python tools/token_report.py mark start  --label texturing --at 2026-01-01T10:00:00Z  # retroactive
  python tools/token_report.py report      --label texturing [--transcript <file.jsonl>]

Supported transcript: Claude Code session JSONL (assistant messages carry `usage`). By
default the newest session of the project containing the current directory is used
(override with VTD_TRANSCRIPT or --transcript), plus its subagent
transcripts. Other agents can pass --transcript with the same JSONL shape.
Marks are stored in .vtd/token-marks.json under the current directory.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

MARKS = Path(".vtd") / "token-marks.json"
FIELDS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def load_marks() -> list[dict]:
    return json.loads(MARKS.read_text(encoding="utf-8")) if MARKS.is_file() else []


def mark(event: str, label: str, at: str | None = None) -> None:
    marks = load_marks()
    time = parse_time(at).astimezone(timezone.utc).isoformat() if at else now()
    marks.append({"label": label, "event": event, "time": time})
    marks.sort(key=lambda item: parse_time(item["time"]))
    MARKS.parent.mkdir(parents=True, exist_ok=True)
    MARKS.write_text(json.dumps(marks, indent=2), encoding="utf-8")
    print(json.dumps(marks[-1]))


def intervals(label: str) -> list[tuple[datetime, datetime]]:
    spans, opened = [], None
    for item in load_marks():
        if item["label"] != label:
            continue
        time = parse_time(item["time"])
        if item["event"] in ("start", "resume") and opened is None:
            opened = time
        elif item["event"] in ("pause", "stop") and opened is not None:
            spans.append((opened, time))
            opened = None
    if opened is not None:
        spans.append((opened, datetime.now(timezone.utc)))
    return spans


def project_key(path: Path) -> str:
    # Claude Code names a project's transcript folder after its path, non-alphanumerics as "-".
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def newest_transcript() -> Path:
    """Newest session of the project that contains the current directory.

    Other projects' sessions running at the same time are ignored; the global newest file is
    only a fallback when no project folder matches.
    """
    if os.environ.get("VTD_TRANSCRIPT"):
        return Path(os.environ["VTD_TRANSCRIPT"])
    root = Path.home() / ".claude" / "projects"
    folders = {d.name.lower(): d for d in root.iterdir() if d.is_dir()} if root.is_dir() else {}
    cwd = Path.cwd().resolve()
    for candidate in (cwd, *cwd.parents):
        folder = folders.get(project_key(candidate).lower())
        files = list(folder.glob("*.jsonl")) if folder else []
        if files:
            return max(files, key=lambda p: p.stat().st_mtime)
    files = [p for d in folders.values() for p in d.glob("*.jsonl")]
    if not files:
        raise SystemExit(f"No session transcripts under {root}; pass --transcript")
    return max(files, key=lambda p: p.stat().st_mtime)


def transcript_files(main: Path, include_subagents: bool) -> list[Path]:
    files = [main]
    side = main.with_suffix("")
    if include_subagents and side.is_dir():
        files += sorted(side.rglob("*.jsonl"))
    return files


def report(label: str, transcript: Path | None, include_subagents: bool) -> None:
    spans = intervals(label)
    if not spans:
        raise SystemExit(f"No marked intervals for label {label!r}; run `mark start --label {label}` first")
    main = transcript or newest_transcript()
    calls = {}
    for path in transcript_files(main, include_subagents):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            message = entry.get("message") or {}
            usage = message.get("usage")
            if entry.get("type") != "assistant" or not usage or "timestamp" not in entry:
                continue
            time = parse_time(entry["timestamp"])
            if not any(start <= time <= end for start, end in spans):
                continue
            # One API response is split over several transcript lines, each with the usage so far: the
            # first knows only the first words of the answer, so the largest value counts.
            call = calls.setdefault(message.get("id") or entry.get("uuid"), dict.fromkeys(FIELDS, 0))
            for field in FIELDS:
                call[field] = max(call[field], int(usage.get(field) or 0))
    totals = {field: sum(call[field] for call in calls.values()) for field in FIELDS}
    fresh_input = totals["input_tokens"] + totals["cache_creation_input_tokens"]
    print(json.dumps({
        "label": label,
        "transcript": str(main),
        "intervals": [{"start": s.isoformat(), "end": e.isoformat(),
                       "minutes": round((e - s).total_seconds() / 60, 1)} for s, e in spans],
        "model_calls": len(calls),
        "tokens": {
            **totals,
            "fresh_input": fresh_input,
            "total_processed": fresh_input + totals["cache_read_input_tokens"] + totals["output_tokens"],
        },
        "note": "cache_read tokens are context re-read from cache; they are billed at a reduced rate",
    }, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    m = sub.add_parser("mark")
    m.add_argument("event", choices=["start", "pause", "resume", "stop"])
    m.add_argument("--label", default="texturing")
    m.add_argument("--at", help="ISO timestamp for a retroactive mark (default: now)")
    r = sub.add_parser("report")
    r.add_argument("--label", default="texturing")
    r.add_argument("--transcript", type=Path)
    r.add_argument("--no-subagents", action="store_true")
    args = parser.parse_args()
    if args.command == "mark":
        mark(args.event, args.label, args.at)
    else:
        report(args.label, args.transcript, not args.no_subagents)


if __name__ == "__main__":
    main()
