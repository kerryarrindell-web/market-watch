"""Sync Trading 212 holdings: public/data/t212.enc.json, readable only on your phone.

Run by the workflow every time prices are fetched. Needs three repository secrets:
  T212_API_KEY, T212_API_SECRET   a READ-ONLY Trading 212 Public API key and its
                                  secret (Trading 212 -> Settings -> API)
  T212_SYNC_PUBLIC_KEY            the "sync key" the app shows under Update ->
                                  Trading 212 sync. It is the public half only.
If any is missing the script does nothing (the app keeps the manual figures).

What it does:
  1. GET /api/v0/equity/positions (official Public API, HTTP Basic: key:secret).
  2. Keeps only VWRP and SGLN: quantity, and walletImpact.totalCost (the amount
     invested, in the account currency). A value the API doesn't give is null,
     never estimated. A fund that isn't in the positions is not held: 0 and 0.
  3. Encrypts that to the phone's public key (ECDH P-256 + HKDF-SHA256 +
     AES-256-GCM, the same steps as WebCrypto in public/portfolio.js). Only the
     private half, kept in the phone's browser, can read it. The feed itself
     cannot read the file back, and nothing personal is written in plain text,
     printed to the (public) workflow log, or committed.

Only when the holdings change: the file also carries `fp`, an HMAC-SHA256 of
the plaintext figures (and the sync key's id) keyed with T212_API_SECRET. If a
new sync gives the same fp, the file is left untouched, so nothing is
committed or deployed. Without the secret, fp reveals nothing about the
figures. The step output `changed=true|false` tells the workflow.

On any failure the previous file is left as it was and the script exits 1, so
the run is marked failed and GitHub emails the owner.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "public" / "data" / "t212.enc.json"
API = "https://live.trading212.com/api/v0/equity/positions"
INFO = b"market-watch t212 v1"
# Trading 212 ticker -> app market id, with the ISIN as a second way to match.
WANTED = {
    "vwrp": {"ticker": "VWRPl_EQ", "isin": "IE00BK5BQT80"},
    "sgln": {"ticker": "SGLNl_EQ", "isin": "IE00B4ND3602"},
}


class SyncError(Exception):
    """A failure whose message is safe to print in a public log (no figures)."""


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    text = text.strip()
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def key_id(public_raw: bytes) -> str:
    return hashlib.sha256(public_raw).hexdigest()[:16]


# ---------------------------------------------------------------- Trading 212

def fetch_positions(key: str, secret: str, opener=urllib.request.urlopen) -> list:
    token = base64.b64encode(f"{key}:{secret}".encode()).decode()
    req = urllib.request.Request(API, headers={
        "Authorization": f"Basic {token}", "Accept": "application/json",
        "User-Agent": "market-watch personal feed"})
    try:
        with opener(req, timeout=30) as r:
            body = r.read()
    except urllib.error.HTTPError as e:     # status only: the body is never logged
        hint = {401: "key or secret rejected", 403: "key lacks the Portfolio permission",
                429: "rate limited"}.get(e.code, "request refused")
        raise SyncError(f"Trading 212 answered HTTP {e.code} ({hint})") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SyncError(f"Couldn't reach Trading 212 ({type(e).__name__})") from None
    try:
        data = json.loads(body)
    except ValueError:
        raise SyncError("Trading 212 sent something that isn't JSON") from None
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        data = data["items"]
    if not isinstance(data, list):
        raise SyncError("Trading 212's positions came back in an unexpected shape")
    return data


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def pick_holdings(positions: list) -> dict:
    """Quantity and amount invested for VWRP and SGLN. Missing values stay None."""
    # Official schema: the ticker (and ISIN) sit in position["instrument"], not at the
    # top level. A position without that object means the response isn't what we
    # expect, so fail loudly rather than report VWRP or SGLN as not held.
    for p in positions:
        if not isinstance(p, dict) or not isinstance(p.get("instrument"), dict) or not p["instrument"].get("ticker"):
            raise SyncError("A Trading 212 position has no instrument.ticker: the API's response shape has changed")
    out = {}
    for mid, ref in WANTED.items():
        hit = None
        for p in positions:
            inst = p["instrument"]
            if inst["ticker"] == ref["ticker"] or (inst.get("isin") and inst.get("isin") == ref["isin"]):
                hit = p
                break
        if hit is None:
            out[mid] = {"units": 0.0, "invested": 0.0, "held": False}
            continue
        wallet = hit.get("walletImpact") if isinstance(hit.get("walletImpact"), dict) else {}
        currency = wallet.get("currency")
        invested = _num(wallet.get("totalCost"))
        if currency not in (None, "GBP"):
            invested = None             # not in pounds: show "no data", don't convert
        out[mid] = {"units": _num(hit.get("quantity")), "invested": invested, "held": True}
    return out


# ---------------------------------------------------------------- encryption

def encrypt(payload: dict, public_raw: bytes) -> dict:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    try:
        phone = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public_raw)
    except ValueError:
        raise SyncError("T212_SYNC_PUBLIC_KEY isn't a valid sync key: copy it again from the app") from None
    eph = ec.generate_private_key(ec.SECP256R1())
    shared = eph.exchange(ec.ECDH(), phone)
    aes = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=INFO).derive(shared)
    iv = os.urandom(12)
    ct = AESGCM(aes).encrypt(iv, json.dumps(payload, separators=(",", ":")).encode(), INFO)
    epk = eph.public_key().public_bytes(serialization.Encoding.X962,
                                        serialization.PublicFormat.UncompressedPoint)
    return {"v": 1, "alg": "ECDH-P256+HKDF-SHA256+A256GCM", "key_id": key_id(public_raw),
            "epk": b64u(epk), "iv": b64u(iv), "ct": b64u(ct)}


def fingerprint(holdings: dict, kid: str, secret: str) -> str:
    """HMAC of the figures that matter, so an unchanged sync can be skipped.
    The key id is included: a new phone key must get a new file it can read."""
    msg = json.dumps({"key_id": kid, "holdings": holdings}, sort_keys=True, separators=(",", ":"))
    return hmac.new(secret.encode(), msg.encode(), hashlib.sha256).hexdigest()


def previous_fp(out: Path) -> str | None:
    try:
        return json.loads(out.read_text()).get("fp")
    except (OSError, ValueError, AttributeError):
        return None


def recovery_needed(status_path: Path) -> bool:
    """Publish a successful recovery even when holdings have not changed."""
    try:
        entry = json.loads(status_path.read_text()).get("t212", {})
        return isinstance(entry, dict) and entry.get("ok") is False
    except (OSError, ValueError, AttributeError):
        return False


def set_output(env, **values) -> None:
    path = env.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as f:
            for k, v in values.items():
                f.write(f"{k}={v}\n")


# ---------------------------------------------------------------- main

def main(env=os.environ, opener=urllib.request.urlopen, out: Path = OUT) -> int:
    key, secret, pub = (env.get(n, "").strip() for n in ("T212_API_KEY", "T212_API_SECRET", "T212_SYNC_PUBLIC_KEY"))
    if not (key and secret and pub):
        print("Trading 212 sync isn't set up (needs T212_API_KEY, T212_API_SECRET and T212_SYNC_PUBLIC_KEY). Skipped.")
        return 0
    try:
        try:
            public_raw = unb64u(pub)
        except ValueError:
            raise SyncError("T212_SYNC_PUBLIC_KEY isn't a valid sync key: copy it again from the app") from None
        positions = fetch_positions(key, secret, opener)
        holdings = pick_holdings(positions)
        fp = fingerprint(holdings, key_id(public_raw), secret)
        if fp == previous_fp(out):
            set_output(env, changed="false", recovered="true" if recovery_needed(out.with_name("status.json")) else "false")
            print("Trading 212 sync: holdings unchanged since the last sync. File left as it is.")
            return 0
        payload = {"synced_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                   "source": "Trading 212 Public API, GET /api/v0/equity/positions",
                   "holdings": holdings}
        record = encrypt(payload, public_raw)
        record["fp"] = fp
    except SyncError as e:
        print(f"::error::Trading 212 sync failed: {e}. The previous synced file is kept.")
        return 1
    set_output(env, changed="true")
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, indent=1))
    tmp.replace(out)
    # Deliberately no figures here: this log is public.
    print(f"Trading 212 sync: encrypted {len(payload['holdings'])} holdings for sync key {record['key_id']}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
