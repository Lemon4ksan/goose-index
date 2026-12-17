"""Check and submit open-licensed Goose repositories to Software Heritage.

    python scripts/archive_swh.py [--limit 30] [--check-only] [--only id,id]

Only repositories with an explicit SPDX license are submitted to Save Code Now.
Unavailable repositories are only checked (read-only) to see whether Software
Heritage already archived a snapshot before they disappeared.
"""

import argparse
import datetime
import json
import os
import pathlib
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from entries import ROOT, load_entries, load_meta  # noqa: E402

API = "https://archive.softwareheritage.org/api/1"
OUT = ROOT / "data" / "swh.json"
UA = "goose-index/1.0 (+https://github.com/safdafang/goose-index)"
REFRESH_DAYS = 30
RECHECK_NONE_DAYS = 90
PENDING_RECHECK_HOURS = 12


class RateLimited(Exception):
    pass


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


def iso_now():
    return utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s):
    if not s:
        return None
    try:
        return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def is_open_licensed(entry, meta):
    lic = entry.get("license_override") or (meta or {}).get("license") or ""
    return lic not in ("", "none", "other")


def swh_request(method, path, token=None):
    """Return (status_code, json_body_or_None, remaining_quota_or_None)."""
    headers = {"User-Agent": UA, "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(API + path, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            rem = r.headers.get("X-RateLimit-Remaining")
            rem = int(rem) if rem and rem.isdigit() else None
            raw = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(raw) if raw.strip() else None), rem
    except urllib.error.HTTPError as ex:
        rem = ex.headers.get("X-RateLimit-Remaining") if ex.headers else None
        rem = int(rem) if rem and rem.isdigit() else None
        if ex.code == 429 or (rem is not None and rem <= 1):
            raise RateLimited(f"HTTP {ex.code} (remaining={rem})") from None
        if ex.code in (400, 403, 404):
            return ex.code, None, rem
        raise RuntimeError(f"SWH {method} {path}: HTTP {ex.code}") from None


def latest_full_visit(url, token=None):
    """Return (snapshot_sha, visit_date_iso, remaining) or (None, None, remaining)."""
    enc = urllib.parse.quote(url, safe=":/")
    code, body, rem = swh_request("GET", f"/origin/{enc}/visits/?per_page=5", token)
    if code != 200 or not isinstance(body, list):
        return None, None, rem
    for v in body:
        if v.get("status") == "full" and v.get("snapshot"):
            dt = (v.get("date") or "")[:19]
            if dt and not dt.endswith("Z"):
                dt += "Z"
            return v["snapshot"], dt, rem
    return None, None, rem


def submit_save(url, token=None):
    """Submit a Save Code Now request for a git origin. Returns (accepted, remaining)."""
    enc = urllib.parse.quote(url, safe=":/")
    code, body, rem = swh_request("POST", f"/origin/save/git/url/{enc}/", token)
    if code == 200 and isinstance(body, dict):
        return body.get("save_request_status") in ("accepted", "pending", "scheduled", "running", "succeeded"), rem
    return False, rem


def needs_check(id_, entry, meta, prev, now):
    """Return priority tuple if this entry should be checked now, or None."""
    repo = (meta or {}).get("canonical_repo") or entry.get("repo")
    if not repo:
        return None
    exists = (meta or {}).get("exists", True)
    stars = (meta or {}).get("stars") or 0
    is_lib = entry["kind"] in ("package", "binding")
    last_checked = parse_iso((prev or {}).get("checked_at"))

    if not exists:
        if prev and prev.get("status") == "archived":
            return None
        if prev and last_checked and (now - last_checked).days < RECHECK_NONE_DAYS:
            return None
        return (0, 0, -stars, id_)

    if not is_open_licensed(entry, meta):
        return None

    if not prev:
        return (2, 0 if is_lib else 1, -stars, id_)

    st = prev.get("status")
    if st == "pending":
        if last_checked and (now - last_checked).total_seconds() < PENDING_RECHECK_HOURS * 3600:
            return None
        return (1, 0 if is_lib else 1, -stars, id_)

    if st == "archived":
        last_visit = parse_iso(prev.get("last_visit"))
        last_commit = parse_iso((meta or {}).get("last_commit"))
        if last_visit and last_commit and last_commit <= last_visit:
            return None
        if last_checked and (now - last_checked).days < REFRESH_DAYS:
            return None
        return (3, 0 if is_lib else 1, -stars, id_)

    if last_checked and (now - last_checked).days < REFRESH_DAYS:
        return None
    return (2, 0 if is_lib else 1, -stars, id_)


def sync(limit=30, check_only=False, only=None):
    token = os.environ.get("SWH_TOKEN") or None
    entries = load_entries()
    meta = load_meta()
    doc = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"version": 1, "entries": {}}
    saved = {k: v for k, v in doc.get("entries", {}).items() if k in entries}
    now = utc_now()

    queue = []
    for id_, (_, e) in entries.items():
        if only and id_ not in only:
            continue
        m = meta.get(id_)
        if only:
            repo = (m or {}).get("canonical_repo") or e.get("repo")
            if repo and (not (m or {}).get("exists", True) or is_open_licensed(e, m)):
                queue.append(((0, 0, 0, id_), id_))
        else:
            prio = needs_check(id_, e, m, saved.get(id_), now)
            if prio is not None:
                queue.append((prio, id_))

    queue.sort(key=lambda item: item[0])
    todo = [id_ for _, id_ in queue[:limit]]
    if not todo:
        print("Software Heritage: nothing due to check")
        return

    checked, archived, submitted = 0, 0, 0
    for id_ in todo:
        e = entries[id_][1]
        m = meta.get(id_) or {}
        repo = m.get("canonical_repo") or e.get("repo")
        exists = m.get("exists", True)
        prev = saved.get(id_) or {}
        stamp = iso_now()
        try:
            snap, visit_dt, rem = latest_full_visit(repo, token)
            checked += 1
            if snap:
                rec = {"url": repo, "status": "archived", "snapshot": snap,
                       "last_visit": visit_dt, "checked_at": stamp}
                # Request a fresher snapshot when a live repo has newer commits.
                last_commit = parse_iso(m.get("last_commit"))
                last_visit = parse_iso(visit_dt)
                if exists and not check_only and last_commit and last_visit and last_commit > last_visit:
                    if rem is None or rem > 4:
                        ok, rem = submit_save(repo, token)
                        if ok:
                            rec["refresh_requested_at"] = stamp
                            submitted += 1
                saved[id_] = rec
                archived += 1
            elif exists and not check_only:
                if rem is not None and rem <= 3:
                    raise RateLimited(f"low quota ({rem})")
                ok, rem = submit_save(repo, token)
                if ok:
                    saved[id_] = {"url": repo, "status": "pending",
                                  "requested_at": prev.get("requested_at") or stamp, "checked_at": stamp}
                    submitted += 1
                else:
                    saved[id_] = {"url": repo, "status": "none", "checked_at": stamp}
            else:
                saved[id_] = {"url": repo, "status": "none", "checked_at": stamp}
            if rem is not None and rem <= 3:
                print(f"Software Heritage: stopping early at {rem} remaining requests")
                break
        except RateLimited as ex:
            print(f"Software Heritage: rate limited ({ex}); saving progress")
            break
        except (RuntimeError, urllib.error.URLError, TimeoutError, OSError) as ex:
            print(f"Software Heritage: {id_} skipped ({ex})")

    out_doc = {"version": 1, "updated_at": iso_now(), "entries": dict(sorted(saved.items()))}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out_doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    total_arch = sum(1 for v in saved.values() if v.get("status") == "archived")
    print(f"Software Heritage: checked {checked}/{len(todo)}, archived {archived}, submitted {submitted} "
          f"(total archived in swh.json: {total_arch})")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--limit", type=int, default=30, help="maximum repositories to check per run")
    ap.add_argument("--check-only", action="store_true", help="only query existing snapshots, do not submit")
    ap.add_argument("--only", default="", help="comma-separated entry ids to check")
    a = ap.parse_args()
    only = {i.strip() for i in a.only.split(",") if i.strip()} if a.only else None
    sync(limit=a.limit, check_only=a.check_only, only=only)


if __name__ == "__main__":
    main()
