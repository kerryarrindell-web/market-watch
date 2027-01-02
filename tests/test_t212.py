import base64
import io
import json
import sys
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "feed"))
import t212  # noqa: E402

from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402
from cryptography.hazmat.primitives.kdf.hkdf import HKDF  # noqa: E402

POSITIONS = [
    {"instrument": {"ticker": "VWRPl_EQ", "isin": "IE00BK5BQT80", "currency": "GBP"},
     "quantity": 4.5123, "averagePricePaid": 140.1,
     "walletImpact": {"currency": "GBP", "totalCost": 640.55, "currentValue": 655.0}},
    {"instrument": {"ticker": "SGLNl_EQ"}, "quantity": 1.25, "averagePricePaid": 6010.0,
     "walletImpact": {"totalCost": 76.1}},
    {"instrument": {"ticker": "AAPL_US_EQ"}, "quantity": 3, "walletImpact": {"totalCost": 500}},
]


def phone_keys():
    priv = ec.generate_private_key(ec.SECP256R1())
    raw = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return priv, raw


def decrypt(record, priv):
    epk = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), t212.unb64u(record["epk"]))
    aes = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=t212.INFO).derive(priv.exchange(ec.ECDH(), epk))
    return json.loads(AESGCM(aes).decrypt(t212.unb64u(record["iv"]), t212.unb64u(record["ct"]), t212.INFO))


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def opener_returning(data, seen=None):
    def opener(req, timeout):
        if seen is not None:
            seen.append(req)
        return FakeResponse(json.dumps(data).encode())
    return opener


def test_picks_only_vwrp_and_sgln_with_quantity_and_total_cost():
    h = t212.pick_holdings(POSITIONS)
    assert h == {"vwrp": {"units": 4.5123, "invested": 640.55, "held": True},
                 "sgln": {"units": 1.25, "invested": 76.1, "held": True}}


def test_missing_cost_is_no_data_and_missing_fund_is_not_held():
    h = t212.pick_holdings([{"instrument": {"ticker": "VWRPl_EQ"}, "quantity": 2}])
    assert h["vwrp"] == {"units": 2.0, "invested": None, "held": True}      # never estimated from avg price
    assert h["sgln"] == {"units": 0.0, "invested": 0.0, "held": False}


def test_non_pound_cost_is_not_converted():
    h = t212.pick_holdings([{"instrument": {"ticker": "SGLNl_EQ"}, "quantity": 1, "walletImpact": {"currency": "EUR", "totalCost": 9}}])
    assert h["sgln"]["invested"] is None


def test_round_trip_only_the_phone_key_can_read(tmp_path):
    priv, raw = phone_keys()
    seen = []
    out = tmp_path / "t212.enc.json"
    env = {"T212_API_KEY": "k", "T212_API_SECRET": "s", "T212_SYNC_PUBLIC_KEY": t212.b64u(raw)}
    assert t212.main(env, opener_returning(POSITIONS, seen), out) == 0
    text = out.read_text()
    assert "640.55" not in text and "4.5123" not in text and "VWRP" not in text   # nothing in plain text
    record = json.loads(text)
    assert record["key_id"] == t212.key_id(raw)
    payload = decrypt(record, priv)
    assert payload["holdings"]["vwrp"]["invested"] == 640.55 and payload["synced_at"]
    auth = seen[0].get_header("Authorization")
    assert auth == "Basic " + base64.b64encode(b"k:s").decode()
    assert seen[0].full_url == "https://live.trading212.com/api/v0/equity/positions"
    other, _ = phone_keys()
    import pytest
    with pytest.raises(Exception):
        decrypt(record, other)


def test_not_set_up_does_nothing(tmp_path):
    out = tmp_path / "t212.enc.json"
    assert t212.main({}, opener_returning(POSITIONS), out) == 0
    assert not out.exists()


def test_failure_keeps_previous_file_and_logs_no_body(tmp_path, capsys):
    _, raw = phone_keys()
    out = tmp_path / "t212.enc.json"
    out.write_text("previous")

    def refused(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b"secret detail"))
    env = {"T212_API_KEY": "k", "T212_API_SECRET": "s", "T212_SYNC_PUBLIC_KEY": t212.b64u(raw)}
    assert t212.main(env, refused, out) == 1
    assert out.read_text() == "previous"
    log = capsys.readouterr().out
    assert "HTTP 401" in log and "secret detail" not in log


def test_bad_sync_key_fails_cleanly(tmp_path):
    out = tmp_path / "t212.enc.json"
    env = {"T212_API_KEY": "k", "T212_API_SECRET": "s", "T212_SYNC_PUBLIC_KEY": "not-a-key"}
    assert t212.main(env, opener_returning(POSITIONS), out) == 1
    assert not out.exists()


def test_ticker_is_read_from_instrument_not_top_level():
    import pytest
    # A top-level ticker is not the official schema: fail loudly, never "not held".
    with pytest.raises(t212.SyncError):
        t212.pick_holdings([{"ticker": "VWRPl_EQ", "quantity": 2, "walletImpact": {"totalCost": 9}}])
    # A misleading top-level field is ignored; instrument.ticker decides.
    h = t212.pick_holdings([{"ticker": "SGLNl_EQ", "instrument": {"ticker": "VWRPl_EQ"}, "quantity": 2}])
    assert h["vwrp"]["held"] and not h["sgln"]["held"]


def test_wrong_shape_fails_run_and_keeps_previous_file(tmp_path):
    _, raw = phone_keys()
    out = tmp_path / "t212.enc.json"
    out.write_text("previous")
    env = {"T212_API_KEY": "k", "T212_API_SECRET": "s", "T212_SYNC_PUBLIC_KEY": t212.b64u(raw)}
    assert t212.main(env, opener_returning([{"ticker": "VWRPl_EQ", "quantity": 1}]), out) == 1
    assert out.read_text() == "previous"


def sync_env(raw, tmp_path, secret="s"):
    return {"T212_API_KEY": "k", "T212_API_SECRET": secret, "T212_SYNC_PUBLIC_KEY": t212.b64u(raw),
            "GITHUB_OUTPUT": str(tmp_path / "gh_output")}


def outputs(tmp_path):
    return (tmp_path / "gh_output").read_text().split()


def test_unchanged_holdings_leave_the_file_alone(tmp_path):
    priv, raw = phone_keys()
    out = tmp_path / "t212.enc.json"
    assert t212.main(sync_env(raw, tmp_path), opener_returning(POSITIONS), out) == 0
    first = out.read_text()
    assert t212.main(sync_env(raw, tmp_path), opener_returning(POSITIONS), out) == 0
    assert out.read_text() == first                       # byte for byte: nothing to commit
    assert outputs(tmp_path) == ["changed=true", "changed=false", "recovered=false"]


def test_changed_figures_or_new_phone_key_write_a_new_file(tmp_path):
    priv, raw = phone_keys()
    out = tmp_path / "t212.enc.json"
    t212.main(sync_env(raw, tmp_path), opener_returning(POSITIONS), out)
    first = out.read_text()
    bought = json.loads(json.dumps(POSITIONS))
    bought[0]["quantity"] += 0.13
    bought[0]["walletImpact"]["totalCost"] += 18
    t212.main(sync_env(raw, tmp_path), opener_returning(bought), out)
    assert out.read_text() != first
    assert decrypt(json.loads(out.read_text()), priv)["holdings"]["vwrp"]["invested"] == 658.55
    second = out.read_text()
    priv2, raw2 = phone_keys()                            # same figures, new phone key
    t212.main(sync_env(raw2, tmp_path), opener_returning(bought), out)
    assert out.read_text() != second
    assert decrypt(json.loads(out.read_text()), priv2)["holdings"]["vwrp"]["units"] == 4.6423
    assert outputs(tmp_path) == ["changed=true"] * 3


def test_fingerprint_is_keyed_with_the_api_secret_and_holds_no_figures(tmp_path):
    _, raw = phone_keys()
    out = tmp_path / "t212.enc.json"
    t212.main(sync_env(raw, tmp_path, secret="s1"), opener_returning(POSITIONS), out)
    rec = json.loads(out.read_text())
    holdings = t212.pick_holdings(POSITIONS)
    assert rec["fp"] == t212.fingerprint(holdings, rec["key_id"], "s1")
    assert rec["fp"] != t212.fingerprint(holdings, rec["key_id"], "s2")
    unkeyed = __import__("hashlib").sha256(json.dumps({"key_id": rec["key_id"], "holdings": holdings},
                                                      sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert rec["fp"] != unkeyed


def test_file_from_before_fingerprints_is_rewritten_once(tmp_path):
    _, raw = phone_keys()
    out = tmp_path / "t212.enc.json"
    out.write_text(json.dumps({"v": 1, "key_id": "x", "epk": "", "iv": "", "ct": ""}))
    assert t212.main(sync_env(raw, tmp_path), opener_returning(POSITIONS), out) == 0
    assert "fp" in json.loads(out.read_text()) and outputs(tmp_path) == ["changed=true"]


def test_unchanged_sync_recovers_failed_status_without_reencrypting(tmp_path):
    _, raw = phone_keys()
    out = tmp_path / "t212.enc.json"
    env = sync_env(raw, tmp_path)
    assert t212.main(env, opener_returning(POSITIONS), out) == 0
    before = out.read_bytes()
    status = tmp_path / "status.json"
    status.write_text(json.dumps({"t212": {"ok": False}}))
    assert t212.main(env, opener_returning(POSITIONS), out) == 0
    assert out.read_bytes() == before
    assert outputs(tmp_path)[-2:] == ["changed=false", "recovered=true"]
    status.write_text(json.dumps({"t212": {"ok": True}}))
    assert t212.main(env, opener_returning(POSITIONS), out) == 0
    assert outputs(tmp_path)[-2:] == ["changed=false", "recovered=false"]
    assert out.read_bytes() == before
