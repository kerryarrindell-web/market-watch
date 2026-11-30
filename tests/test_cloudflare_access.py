import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import cloudflare_access as ca  # noqa: E402


class FakeCF(ca.CF):
    """In-memory stand-in for the Cloudflare API."""
    def __init__(self, project=None, apps=None, deployments=None):
        self.project, self.apps, self.deps, self.calls = project, apps or [], deployments or [], []
        self.policies = {}

    def call(self, method, path, body=None, ok404=False):
        self.calls.append((method, path.split("?")[0]))
        if path == f"/pages/projects/{ca.PROJECT}" and method == "GET":
            return self.project
        if path == "/pages/projects" and method == "POST":
            self.project = {"name": body["name"], "subdomain": "market-watch-x1.pages.dev"}
            return self.project
        if path.startswith("/access/apps?") and method == "GET":
            return self.apps
        if path == "/access/apps" and method == "POST":
            app = dict(body, id=f"app{len(self.apps)}"); self.apps.append(app); return app
        if path.endswith("/policies") and method == "GET":
            return self.policies.get(path.split("/")[3], [])
        if path.endswith("/policies") and method == "POST":
            pol = dict(body, id="p1"); self.policies.setdefault(path.split("/")[3], []).append(pol); return pol
        if "/policies/" in path and method == "PUT":
            return body
        if path.startswith(f"/pages/projects/{ca.PROJECT}/deployments"):
            return self.deps
        raise AssertionError(f"unexpected call {method} {path}")


def test_access_goes_on_production_and_every_preview_before_publishing():
    cf = FakeCF()
    sub = ca.ensure_project(cf)
    domains = ca.ensure_access(cf, sub, ["owner@example.org"])
    assert domains == ["market-watch-x1.pages.dev", "*.market-watch-x1.pages.dev"]
    assert {a["domain"] for a in cf.apps} == set(domains)
    for a in cf.apps:
        pol = cf.policies[a["id"]][0]
        assert pol["decision"] == "allow" and pol["include"] == [{"email": {"email": "owner@example.org"}}]
    # no publishing call is ever made by 'ensure'
    assert not any("deploy" in p for _, p in cf.calls)


def test_existing_open_policy_is_refused():
    cf = FakeCF(project={"subdomain": "mw.pages.dev"}, apps=[{"id": "a1", "domain": "mw.pages.dev"}])
    cf.policies["a1"] = [{"id": "x", "name": "Everyone", "decision": "bypass", "include": [{"everyone": {}}]}]
    with pytest.raises(SystemExit):
        ca.ensure_access(cf, "mw.pages.dev", ["owner@example.org"])


def test_emails_required(monkeypatch):
    monkeypatch.setenv("ACCESS_ALLOWED_EMAILS", "")
    with pytest.raises(SystemExit):
        ca.emails()


def test_verify_flags_any_address_that_shows_content():
    cf = FakeCF(project={"subdomain": "mw.pages.dev"},
                deployments=[{"url": "https://abc123.mw.pages.dev", "aliases": ["https://main.mw.pages.dev"]}])
    login = "https://team.cloudflareaccess.com/cdn-cgi/access/login/mw.pages.dev"
    assert ca.verify(cf, "mw.pages.dev", check=lambda u: (302, login))
    exposed = lambda u: (200, "") if u.startswith("https://abc123.") else (302, login)
    assert not ca.verify(cf, "mw.pages.dev", check=exposed)


def test_protected_statuses():
    assert ca.is_protected(403, "") and ca.is_protected(401, "")
    assert ca.is_protected(302, "https://x.cloudflareaccess.com/cdn-cgi/access/login")
    assert not ca.is_protected(200, "") and not ca.is_protected(303, "/login")
