"""Cloudflare Pages + Access for the private copy of Market watch.

  python3 tools/cloudflare_access.py ensure   # project exists, Access protects every address
  python3 tools/cloudflare_access.py verify   # a signed-out visitor sees nothing, anywhere

Environment (GitHub secrets):
  CLOUDFLARE_API_TOKEN    Account: Cloudflare Pages Edit + Access: Apps and Policies Edit
  CLOUDFLARE_ACCOUNT_ID
  ACCESS_ALLOWED_EMAILS   comma-separated emails allowed through Access (never printed)

"ensure" runs BEFORE anything is published: it creates the Pages project (empty) if
needed, then an Access application for the production address and one for every
preview/branch address (*.<project>.pages.dev), each allowing only those emails.
If any of that fails it exits non-zero and the workflow does not publish.
"verify" runs AFTER publishing: it requests the production address, the branch
alias and every listed deployment URL with no cookies and no redirects followed,
and fails if any of them returns content instead of an Access sign-in redirect or
a refusal.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request

API = "https://api.cloudflare.com/client/v4"
PROJECT = os.environ.get("CF_PAGES_PROJECT", "market-watch")
APP_PREFIX = "Market watch"
POLICY_NAME = "Owner only"


class CF:
    def __init__(self, token: str, account: str, opener=None):
        self.token, self.account = token, account
        self.open = opener or urllib.request.urlopen

    def call(self, method: str, path: str, body: dict | None = None, ok404: bool = False):
        req = urllib.request.Request(f"{API}/accounts/{self.account}{path}", method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        try:
            with self.open(req, timeout=30) as r:
                data = json.load(r)
        except urllib.error.HTTPError as e:
            if ok404 and e.code == 404:
                return None
            try:
                errs = json.load(e).get("errors")
            except Exception:
                errs = None
            raise SystemExit(f"Cloudflare API {method} {path.split('?')[0]} failed: HTTP {e.code} {errs}")
        if not data.get("success"):
            raise SystemExit(f"Cloudflare API {method} {path.split('?')[0]} failed: {data.get('errors')}")
        return data.get("result")


def emails() -> list[str]:
    found = [e.strip() for e in os.environ.get("ACCESS_ALLOWED_EMAILS", "").split(",") if e.strip()]
    if not found or not all(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e) for e in found):
        raise SystemExit("ACCESS_ALLOWED_EMAILS is missing or not a list of email addresses.")
    return found


def ensure_project(cf: CF) -> str:
    proj = cf.call("GET", f"/pages/projects/{PROJECT}", ok404=True)
    if proj is None:
        proj = cf.call("POST", "/pages/projects", {"name": PROJECT, "production_branch": "main"})
        print(f"Created Pages project '{PROJECT}' (nothing published yet).")
    sub = proj.get("subdomain")
    if not sub or not sub.endswith(".pages.dev"):
        raise SystemExit("Could not read the project's pages.dev address.")
    return sub


def ensure_access(cf: CF, subdomain: str, allowed: list[str]) -> list[str]:
    apps = cf.call("GET", "/access/apps?per_page=100") or []
    domains = [subdomain, f"*.{subdomain}"]                 # production + every preview/branch address
    include = [{"email": {"email": e}} for e in allowed]
    for domain in domains:
        app = next((a for a in apps if a.get("domain") == domain), None)
        if app is None:
            app = cf.call("POST", "/access/apps", {
                "name": f"{APP_PREFIX} ({'previews' if domain.startswith('*.') else 'site'})",
                "domain": domain, "type": "self_hosted",
                "session_duration": "720h", "app_launcher_visible": False,
            })
            print(f"Access application created for {domain}")
        policies = cf.call("GET", f"/access/apps/{app['id']}/policies") or []
        mine = next((p for p in policies if p.get("name") == POLICY_NAME), None)
        body = {"name": POLICY_NAME, "decision": "allow", "include": include, "precedence": 1}
        if mine is None:
            cf.call("POST", f"/access/apps/{app['id']}/policies", body)
        else:
            cf.call("PUT", f"/access/apps/{app['id']}/policies/{mine['id']}", body)
        others = [p for p in policies if p.get("name") != POLICY_NAME and p.get("decision") in ("allow", "bypass")]
        if others:
            raise SystemExit(f"{domain}: other allow/bypass policies exist ({len(others)}); remove them so only you can get in.")
        print(f"Access protects {domain} (allowed: {len(allowed)} email(s)).")
    return domains


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def signed_out_status(url: str, opener=None) -> tuple[int, str]:
    """Status and Location for a request with no cookies, not following redirects."""
    op = opener or urllib.request.build_opener(NoRedirect)
    req = urllib.request.Request(url, headers={"User-Agent": "market-watch access check", "Accept": "text/html,*/*"})
    try:
        with op.open(req, timeout=30) as r:
            return r.status, r.headers.get("Location", "")
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Location", "") if e.headers else ""


def is_protected(status: int, location: str) -> bool:
    if status in (401, 403):
        return True
    return status in (301, 302, 303, 307, 308) and "cloudflareaccess.com" in location


def verify(cf: CF, subdomain: str, check=signed_out_status) -> bool:
    deps = cf.call("GET", f"/pages/projects/{PROJECT}/deployments?per_page=25") or []
    urls = {f"https://{subdomain}/", f"https://{subdomain}/data/prices.json", f"https://main.{subdomain}/"}
    for d in deps:
        if d.get("url"):
            urls.add(d["url"].rstrip("/") + "/")
            urls.add(d["url"].rstrip("/") + "/data/prices.json")
        for alias in d.get("aliases") or []:
            urls.add(alias.rstrip("/") + "/")
    bad = []
    for url in sorted(urls):
        status, loc = check(url)
        ok = is_protected(status, loc)
        print(f"  {'protected' if ok else 'EXPOSED  '}  {status}  {url}")
        if not ok:
            bad.append(url)
    print(f"Checked {len(urls)} address(es) as a signed-out visitor: "
          + ("none show content." if not bad else f"{len(bad)} EXPOSED."))
    return not bad


def main(argv: list[str]) -> int:
    token, account = os.environ.get("CLOUDFLARE_API_TOKEN"), os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    if not token or not account:
        raise SystemExit("CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID are needed.")
    cf = CF(token, account)
    if argv[:1] == ["ensure"]:
        sub = ensure_project(cf)
        ensure_access(cf, sub, emails())
        print(f"Ready to publish to https://{sub}/ (Access first, then content).")
        return 0
    if argv[:1] == ["verify"]:
        return 0 if verify(cf, ensure_project(cf)) else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
