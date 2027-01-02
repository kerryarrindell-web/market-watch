"""The Trading 212 sync must be checked on every run, not only when the price
timetable says an update is due (run #97: a manual run skipped it), and its
result committed and published only when the holdings changed or it failed."""
import re
from pathlib import Path

WF = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "market-watch.yml").read_text()
SYNC_ON = "steps.sync_cfg.outputs.on == 'true'"
SYNC_NEWS = "steps.t212.outputs.changed == 'true' || steps.t212.outputs.recovered == 'true' || steps.t212.outcome == 'failure'"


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


def test_sync_can_run_on_every_run():
    assert SYNC_ON in step_if("pip install")


def test_sync_is_committed_and_published_only_when_it_changed_recovered_or_failed():
    for marker in ("Record update status", "Commit updated data",
                   "actions/configure-pages", "actions/upload-pages-artifact"):
        cond = step_if(marker)
        assert SYNC_NEWS in cond and SYNC_ON not in cond, marker
    publish = re.search(r"publish: \$\{\{(.+)\}\}", WF).group(1)
    assert SYNC_NEWS in publish and SYNC_ON not in publish


def test_no_node20_actions():
    for old in ("checkout@v4", "setup-python@v5", "configure-pages@v5", "upload-pages-artifact@v3", "deploy-pages@v4"):
        assert old not in WF, old


def test_failure_is_reported_even_without_a_deploy():
    report = WF.split("\n  report:")[1]
    assert "always() && needs.build.outputs.failed == 'true'" in report
