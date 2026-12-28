#!/usr/bin/env python3
"""
agent_lease.py — Zero-dependency four-layer concurrency & worktree lease manager
for running parallel AI coding agents safely on shared repositories.

Concurrency model:
  L0  Read-only research / review     -> lock-free, always parallel
  L1  Source-code edits               -> git worktree or explicit file-path leases
  L2  Exclusive resources (res:...)   -> short-lived global mutexes (merge, deploy, signer)
  L3  Append-only checkpoints         -> SQLite WAL transactions, lock-free

Usage:
  python3 tools/agent_lease.py acquire --owner agent-a --task feat-auth --mode worktree --path /repo-wt-a
  python3 tools/agent_lease.py expand  --owner agent-a --token <tok> --res merge:main
  python3 tools/agent_lease.py shrink  --owner agent-a --token <tok> --res merge:main
  python3 tools/agent_lease.py checkpoint --owner agent-a --task feat-auth --status VERIFIED --summary "tests green"
  python3 tools/agent_lease.py park    --owner agent-a --token <tok> --note "waiting on review"
  python3 tools/agent_lease.py release --owner agent-a --token <tok>
  python3 tools/agent_lease.py status
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

DEFAULT_DB = Path(os.environ.get("AGENT_LEASE_DB", ".agentops/leases.sqlite"))
DEFAULT_TTL = 1800  # 30 minutes


def _norm_path(raw: str) -> str:
    return str(Path(raw).expanduser().resolve())


def _paths_overlap(a: str, b: str) -> bool:
    pa = Path(a)
    pb = Path(b)
    return pa == pb or pa in pb.parents or pb in pa.parents


def _pid_alive(pid: int | None) -> bool:
    if pid is None or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _git_is_dirty(path: str) -> bool:
    p = Path(path)
    check_dir = p if p.is_dir() else p.parent
    if not check_dir.exists():
        return False
    try:
        res = subprocess.run(
            ["git", "-C", str(check_dir), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return res.returncode == 0 and bool(res.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return False


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS leases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner TEXT NOT NULL,
            task TEXT NOT NULL,
            mode TEXT NOT NULL,
            paths_json TEXT NOT NULL,
            resources_json TEXT NOT NULL,
            state TEXT NOT NULL,
            token TEXT NOT NULL UNIQUE,
            pid INTEGER,
            ttl_sec INTEGER NOT NULL,
            created_at REAL NOT NULL,
            heartbeat_at REAL NOT NULL,
            note TEXT
        );
        CREATE TABLE IF NOT EXISTS checkpoints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner TEXT NOT NULL,
            task TEXT NOT NULL,
            status TEXT NOT NULL,
            evidence TEXT,
            summary TEXT NOT NULL,
            created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            at REAL NOT NULL,
            action TEXT NOT NULL,
            owner TEXT NOT NULL,
            task TEXT NOT NULL,
            detail TEXT
        );
        """
    )
    return conn


def _classify(row: sqlite3.Row, now: float) -> dict[str, Any]:
    paths = json.loads(row["paths_json"])
    resources = json.loads(row["resources_json"])
    raw_state = row["state"]
    expires_at = row["heartbeat_at"] + row["ttl_sec"]
    alive = _pid_alive(row["pid"])
    effective = raw_state
    if raw_state == "ACTIVE" and now > expires_at and not alive:
        effective = "STALE"
    return {
        "id": row["id"],
        "owner": row["owner"],
        "task": row["task"],
        "mode": row["mode"],
        "paths": paths,
        "resources": resources,
        "state": effective,
        "raw_state": raw_state,
        "pid": row["pid"],
        "live_writer": alive,
        "ttl_sec": row["ttl_sec"],
        "created_at": row["created_at"],
        "heartbeat_at": row["heartbeat_at"],
        "expires_at": expires_at,
        "ttl_remaining_sec": round(max(0.0, expires_at - now), 1),
        "note": row["note"],
    }


def _log(conn: sqlite3.Connection, now: float, action: str, owner: str, task: str, detail: str = "") -> None:
    conn.execute(
        "INSERT INTO audit_events(at, action, owner, task, detail) VALUES(?,?,?,?,?)",
        (now, action, owner, task, detail),
    )


def acquire(
    db_path: Path,
    owner: str,
    task: str,
    mode: str,
    paths: list[str],
    resources: list[str],
    ttl_sec: int = DEFAULT_TTL,
    pid: int | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    ts = time.time() if now is None else now
    norm_paths = sorted({_norm_path(p) for p in paths})
    norm_res = sorted({r if r.startswith("res:") else f"res:{r}" for r in resources})

    if mode in ("worktree", "paths") and not norm_paths:
        return {"ok": False, "error": f"mode '{mode}' requires at least one --path"}
    if mode == "resource" and not norm_res:
        return {"ok": False, "error": "mode 'resource' requires at least one --res"}

    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute("SELECT * FROM leases WHERE state IN ('ACTIVE', 'PARKED')").fetchall()
        reclaimed: list[dict[str, Any]] = []
        conflicts: list[dict[str, Any]] = []

        for row in rows:
            info = _classify(row, ts)
            if info["owner"] == owner and info["task"] == task:
                continue

            res_hit = sorted(set(norm_res) & set(info["resources"]))
            path_hit = [
                (p1, p2)
                for p1 in norm_paths
                for p2 in info["paths"]
                if _paths_overlap(p1, p2)
            ]
            if not res_hit and not path_hit:
                continue

            if info["state"] == "STALE":
                dirty = any(_git_is_dirty(p) for p in info["paths"])
                if dirty:
                    conflicts.append(
                        {
                            "reason": "STALE_DIRTY",
                            "holder": info["owner"],
                            "task": info["task"],
                            "paths": [p[1] for p in path_hit],
                            "resources": res_hit,
                        }
                    )
                else:
                    conn.execute("UPDATE leases SET state='RECLAIMED' WHERE id=?", (row["id"],))
                    _log(conn, ts, "reclaim", owner, task, f"reclaimed stale lease #{row['id']} from {info['owner']}")
                    reclaimed.append({"id": row["id"], "prior_owner": info["owner"], "task": info["task"]})
            else:
                conflicts.append(
                    {
                        "reason": info["state"],
                        "holder": info["owner"],
                        "task": info["task"],
                        "paths": [p[1] for p in path_hit],
                        "resources": res_hit,
                    }
                )

        if conflicts:
            conn.execute("ROLLBACK")
            return {"ok": False, "error": "CONFLICT", "conflicts": conflicts}

        token = secrets.token_hex(20)
        conn.execute(
            """
            INSERT INTO leases(owner, task, mode, paths_json, resources_json, state, token, pid, ttl_sec, created_at, heartbeat_at, note)
            VALUES(?,?,?,?,?,'ACTIVE',?,?,?,?,?,NULL)
            """,
            (owner, task, mode, json.dumps(norm_paths), json.dumps(norm_res), token, pid, ttl_sec, ts, ts),
        )
        _log(conn, ts, "acquire", owner, task, f"mode={mode} paths={len(norm_paths)} res={len(norm_res)}")
        conn.execute("COMMIT")
        return {
            "ok": True,
            "owner": owner,
            "task": task,
            "mode": mode,
            "paths": norm_paths,
            "resources": norm_res,
            "ttl_sec": ttl_sec,
            "token": token,
            "reclaimed": reclaimed,
        }
    finally:
        conn.close()


def _load_owned(conn: sqlite3.Connection, owner: str, token: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM leases WHERE owner=? AND token=? AND state IN ('ACTIVE', 'PARKED')",
        (owner, token),
    ).fetchone()


def expand(
    db_path: Path,
    owner: str,
    token: str,
    paths: list[str],
    resources: list[str],
    now: float | None = None,
) -> dict[str, Any]:
    ts = time.time() if now is None else now
    add_paths = sorted({_norm_path(p) for p in paths})
    add_res = sorted({r if r.startswith("res:") else f"res:{r}" for r in resources})

    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        mine = _load_owned(conn, owner, token)
        if not mine:
            conn.execute("ROLLBACK")
            return {"ok": False, "error": "INVALID_TOKEN"}

        others = conn.execute(
            "SELECT * FROM leases WHERE state IN ('ACTIVE', 'PARKED') AND id != ?",
            (mine["id"],),
        ).fetchall()
        for row in others:
            info = _classify(row, ts)
            if info["state"] == "STALE":
                continue
            if set(add_res) & set(info["resources"]) or any(
                _paths_overlap(p1, p2) for p1 in add_paths for p2 in info["paths"]
            ):
                conn.execute("ROLLBACK")
                return {
                    "ok": False,
                    "error": "CONFLICT",
                    "holder": info["owner"],
                    "task": info["task"],
                }

        merged_paths = sorted(set(json.loads(mine["paths_json"])) | set(add_paths))
        merged_res = sorted(set(json.loads(mine["resources_json"])) | set(add_res))
        conn.execute(
            "UPDATE leases SET paths_json=?, resources_json=?, state='ACTIVE', heartbeat_at=? WHERE id=?",
            (json.dumps(merged_paths), json.dumps(merged_res), ts, mine["id"]),
        )
        _log(conn, ts, "expand", owner, mine["task"], f"+paths={len(add_paths)} +res={add_res}")
        conn.execute("COMMIT")
        return {"ok": True, "paths": merged_paths, "resources": merged_res}
    finally:
        conn.close()


def shrink(
    db_path: Path,
    owner: str,
    token: str,
    paths: list[str],
    resources: list[str],
    now: float | None = None,
) -> dict[str, Any]:
    ts = time.time() if now is None else now
    rem_paths = {_norm_path(p) for p in paths}
    rem_res = {r if r.startswith("res:") else f"res:{r}" for r in resources}

    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        mine = _load_owned(conn, owner, token)
        if not mine:
            conn.execute("ROLLBACK")
            return {"ok": False, "error": "INVALID_TOKEN"}
        new_paths = sorted(set(json.loads(mine["paths_json"])) - rem_paths)
        new_res = sorted(set(json.loads(mine["resources_json"])) - rem_res)
        conn.execute(
            "UPDATE leases SET paths_json=?, resources_json=?, heartbeat_at=? WHERE id=?",
            (json.dumps(new_paths), json.dumps(new_res), ts, mine["id"]),
        )
        _log(conn, ts, "shrink", owner, mine["task"], f"-paths={len(rem_paths)} -res={sorted(rem_res)}")
        conn.execute("COMMIT")
        return {"ok": True, "paths": new_paths, "resources": new_res}
    finally:
        conn.close()


def park(db_path: Path, owner: str, token: str, note: str = "", now: float | None = None) -> dict[str, Any]:
    ts = time.time() if now is None else now
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        mine = _load_owned(conn, owner, token)
        if not mine:
            conn.execute("ROLLBACK")
            return {"ok": False, "error": "INVALID_TOKEN"}
        # Parking automatically frees exclusive L2 res: locks while preserving L1 dirty worktree claim
        conn.execute(
            "UPDATE leases SET state='PARKED', resources_json='[]', heartbeat_at=?, note=? WHERE id=?",
            (ts, note, mine["id"]),
        )
        _log(conn, ts, "park", owner, mine["task"], note)
        conn.execute("COMMIT")
        return {"ok": True, "state": "PARKED", "resources": []}
    finally:
        conn.close()


def release(db_path: Path, owner: str, token: str, now: float | None = None) -> dict[str, Any]:
    ts = time.time() if now is None else now
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        mine = _load_owned(conn, owner, token)
        if not mine:
            conn.execute("ROLLBACK")
            return {"ok": False, "error": "INVALID_TOKEN"}
        conn.execute("UPDATE leases SET state='RELEASED', heartbeat_at=? WHERE id=?", (ts, mine["id"]))
        _log(conn, ts, "release", owner, mine["task"], "")
        conn.execute("COMMIT")
        return {"ok": True, "state": "RELEASED"}
    finally:
        conn.close()


def checkpoint(
    db_path: Path,
    owner: str,
    task: str,
    status: str,
    summary: str,
    evidence: str = "",
    now: float | None = None,
) -> dict[str, Any]:
    ts = time.time() if now is None else now
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "INSERT INTO checkpoints(owner, task, status, evidence, summary, created_at) VALUES(?,?,?,?,?,?)",
            (owner, task, status, evidence, summary, ts),
        )
        conn.execute("COMMIT")
        return {"ok": True, "checkpoint_id": cur.lastrowid, "status": status}
    finally:
        conn.close()


def status(db_path: Path, events: int = 10, now: float | None = None) -> dict[str, Any]:
    ts = time.time() if now is None else now
    conn = _connect(db_path)
    try:
        rows = conn.execute("SELECT * FROM leases WHERE state IN ('ACTIVE', 'PARKED') ORDER BY id DESC").fetchall()
        leases = [_classify(r, ts) for r in rows]
        ev_rows = conn.execute(
            "SELECT id, at, action, owner, task, detail FROM audit_events ORDER BY id DESC LIMIT ?",
            (events,),
        ).fetchall()
        cp_rows = conn.execute(
            "SELECT id, owner, task, status, evidence, summary, created_at FROM checkpoints ORDER BY id DESC LIMIT 10"
        ).fetchall()
        return {
            "ok": True,
            "summary": {
                "active": sum(1 for x in leases if x["state"] == "ACTIVE"),
                "parked": sum(1 for x in leases if x["state"] == "PARKED"),
                "stale": sum(1 for x in leases if x["state"] == "STALE"),
            },
            "leases": leases,
            "checkpoints": [dict(r) for r in cp_rows],
            "events": [dict(r) for r in ev_rows],
        }
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Four-layer concurrency & worktree lease manager for AI coding agents.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="SQLite database path")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_acq = sub.add_parser("acquire")
    p_acq.add_argument("--owner", required=True)
    p_acq.add_argument("--task", required=True)
    p_acq.add_argument("--mode", choices=["worktree", "paths", "resource"], default="worktree")
    p_acq.add_argument("--path", action="append", default=[])
    p_acq.add_argument("--res", action="append", default=[])
    p_acq.add_argument("--ttl", type=int, default=DEFAULT_TTL)
    p_acq.add_argument("--pid", type=int, default=None)

    p_exp = sub.add_parser("expand")
    p_exp.add_argument("--owner", required=True)
    p_exp.add_argument("--token", required=True)
    p_exp.add_argument("--path", action="append", default=[])
    p_exp.add_argument("--res", action="append", default=[])

    p_shr = sub.add_parser("shrink")
    p_shr.add_argument("--owner", required=True)
    p_shr.add_argument("--token", required=True)
    p_shr.add_argument("--path", action="append", default=[])
    p_shr.add_argument("--res", action="append", default=[])

    p_prk = sub.add_parser("park")
    p_prk.add_argument("--owner", required=True)
    p_prk.add_argument("--token", required=True)
    p_prk.add_argument("--note", default="")

    p_rel = sub.add_parser("release")
    p_rel.add_argument("--owner", required=True)
    p_rel.add_argument("--token", required=True)

    p_cp = sub.add_parser("checkpoint")
    p_cp.add_argument("--owner", required=True)
    p_cp.add_argument("--task", required=True)
    p_cp.add_argument("--status", choices=["VERIFIED", "PARTIAL", "BLOCKED"], required=True)
    p_cp.add_argument("--summary", required=True)
    p_cp.add_argument("--evidence", default="")

    p_st = sub.add_parser("status")
    p_st.add_argument("--events", type=int, default=10)

    args = parser.parse_args(argv)
    if args.cmd == "acquire":
        res = acquire(args.db, args.owner, args.task, args.mode, args.path, args.res, args.ttl, args.pid)
    elif args.cmd == "expand":
        res = expand(args.db, args.owner, args.token, args.path, args.res)
    elif args.cmd == "shrink":
        res = shrink(args.db, args.owner, args.token, args.path, args.res)
    elif args.cmd == "park":
        res = park(args.db, args.owner, args.token, args.note)
    elif args.cmd == "release":
        res = release(args.db, args.owner, args.token)
    elif args.cmd == "checkpoint":
        res = checkpoint(args.db, args.owner, args.task, args.status, args.summary, args.evidence)
    else:
        res = status(args.db, args.events)

    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
