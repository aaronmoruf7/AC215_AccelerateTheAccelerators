"""Explicit local scripted HTTP fixture, then GET-only checks after container restart."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def local_url(value):
    parsed = urlsplit(value)
    if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"}
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in {"", "/"}):
        raise ValueError("Only an isolated loopback HTTP demo URL is permitted")
    return value.rstrip("/")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode()).hexdigest()


def request(base, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = Request(base + path, data=data, headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=30) as response:
        return json.load(response)


def baseline(base, sid):
    state = request(base, f"/api/sessions/{sid}")
    report = request(base, f"/api/sessions/{sid}/report")
    reviewer = request(base, f"/api/sessions/{sid}/reviewer")
    if state["status"] != "finished" or len(state["assessments"]) != 1:
        raise ValueError("Expected one assessed answer in a finished scripted fixture")
    return {"session_id": sid, "revision": state["revision"],
            "model_calls": len(state["model_calls"]), "report_sha256": digest(report),
            "reviewer_sha256": digest(reviewer)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8002")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--record", type=Path, help="Create one synthetic demo; new output only")
    group.add_argument("--verify", type=Path, help="Read-only comparison after restart")
    args = parser.parse_args()
    base = local_url(args.base_url)
    if args.record and args.record.exists():
        raise FileExistsError("Record already exists; choose a new output path")
    health = request(base, "/api/health")
    if (health.get("mode") != "demo" or health.get("reasoning_provider") != "scripted_demo"
            or health.get("storage") != "sqlite"):
        raise ValueError("This helper only verifies the isolated scripted SQLite demo")
    if args.verify:
        expected = json.loads(args.verify.read_text())
        actual = baseline(base, expected["session_id"])
        checks = {key: expected[key] == value for key, value in actual.items()}
        print(json.dumps({"read_only": True, "checks": checks, "passed": all(checks.values())}))
        return 0 if all(checks.values()) else 1
    state = request(base, "/api/sessions", {
        "application": "We build industrial quotation software for small CNC machine shops. Our prototype imports spreadsheets and matches parts for manual review. We have not measured savings.",
        "profile_id": "generic_accelerator_demo", "clock_mode": "untimed",
    })
    sid = state["session_id"]
    state = request(base, f"/api/sessions/{sid}/start", {"expected_revision": state["revision"]})
    state = request(base, f"/api/sessions/{sid}/answers", {
        "expected_revision": state["revision"], "client_message_id": "ms4-persistence-answer-01",
        "answer": "We do not have measured evidence for this question yet.", "skip": False,
    })
    request(base, f"/api/sessions/{sid}/finish", {"expected_revision": state["revision"]})
    result = baseline(base, sid)
    args.record.parent.mkdir(parents=True, exist_ok=True)
    with args.record.open("x") as output:
        json.dump(result, output, indent=2)
        output.write("\n")
    print(json.dumps({"fixture_created": True, **result}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
