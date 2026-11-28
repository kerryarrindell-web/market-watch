"""Record how the last update of each data file went: public/data/status.json.

Run by the workflow after the update steps, e.g.
  python3 feed/status.py prices=success briefing=failure holdings=skipped
An outcome of 'skipped' (step not run this time) leaves that entry unchanged.
The app reads this to warn when an update failed, while still showing the
previous data.
"""
import datetime as dt
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "public" / "data" / "status.json"


def main(argv: list[str]) -> int:
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    try:
        status = json.loads(OUT.read_text())
    except Exception:
        status = {}
    for arg in argv:
        name, _, outcome = arg.partition("=")
        if outcome not in ("success", "failure"):
            continue
        entry = status.get(name, {})
        entry.update(last_attempt=now, ok=outcome == "success")
        if outcome == "success":
            entry["last_success"] = now
        status[name] = entry
    OUT.write_text(json.dumps(status, indent=1))
    print(json.dumps(status))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
