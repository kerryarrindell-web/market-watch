"""The Trading 212 sync must run, commit and publish on every run, not only when
the price timetable says an update is due (run #97: a manual run skipped it)."""
import re
from pathlib import Path

WF = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "market-watch.yml").read_text()
SYNC_ON = "steps.sync_cfg.outputs.on == 'true'"


def step_if(marker: str) -> str:
    """The `if:` of the build step whose name or uses line contains `marker`."""
    steps = re.split(r"\n      - ", WF.split("\n  deploy:")[0])
    hits = [s for s in steps if marker in s]
    assert len(hits) == 1, marker
    m = re.search(r"^\s*(?:- )?if: (.+)$", hits[0], re.M)
    return m.group(1) if m else ""


def test_sync_step_depends_only_on_its_secrets():
    cond = step_if("Sync Trading 212 holdings")
    assert SYNC_ON in cond and "decide" not in cond


def test_sync_result_is_installed_recorded_committed_and_published():
    for marker in ("pip install", "Record update status", "Commit updated data",
                   "actions/configure-pages", "actions/upload-pages-artifact"):
        assert SYNC_ON in step_if(marker), marker
    publish = re.search(r"publish: \$\{\{(.+)\}\}", WF).group(1)
    assert SYNC_ON in publish


def test_failure_is_reported_even_without_a_deploy():
    report = WF.split("\n  report:")[1]
    assert "always() && needs.build.outputs.failed == 'true'" in report
