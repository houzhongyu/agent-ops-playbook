#!/usr/bin/env python3
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import sys

sys.path.insert(0, str(ROOT / "tools"))
import agent_lease  # noqa: E402
import leak_audit  # noqa: E402


class TestAgentLease(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "leases.sqlite"
        self.wt_a = Path(self.tmp.name) / "wt-a"
        self.wt_b = Path(self.tmp.name) / "wt-b"
        self.wt_a.mkdir()
        self.wt_b.mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_parallel_disjoint_worktrees_succeed(self) -> None:
        r1 = agent_lease.acquire(self.db, "agent-a", "feat-auth", "worktree", [str(self.wt_a)], [])
        r2 = agent_lease.acquire(self.db, "agent-b", "fix-parser", "worktree", [str(self.wt_b)], [])
        self.assertTrue(r1["ok"])
        self.assertTrue(r2["ok"])
        st = agent_lease.status(self.db)
        self.assertEqual(st["summary"]["active"], 2)

    def test_overlapping_path_conflict_blocked(self) -> None:
        r1 = agent_lease.acquire(self.db, "agent-a", "feat-auth", "worktree", [str(self.wt_a)], [])
        self.assertTrue(r1["ok"])
        nested = self.wt_a / "src" / "main.py"
        r2 = agent_lease.acquire(self.db, "agent-b", "edit-same", "paths", [str(nested)], [])
        self.assertFalse(r2["ok"])
        self.assertEqual(r2["error"], "CONFLICT")
        self.assertEqual(r2["conflicts"][0]["holder"], "agent-a")

    def test_l2_resource_mutex_expand_and_shrink(self) -> None:
        r1 = agent_lease.acquire(self.db, "agent-a", "feat-auth", "worktree", [str(self.wt_a)], [])
        r2 = agent_lease.acquire(self.db, "agent-b", "fix-parser", "worktree", [str(self.wt_b)], [])
        e1 = agent_lease.expand(self.db, "agent-a", r1["token"], [], ["merge:main"])
        self.assertTrue(e1["ok"])
        e2 = agent_lease.expand(self.db, "agent-b", r2["token"], [], ["merge:main"])
        self.assertFalse(e2["ok"])
        self.assertEqual(e2["error"], "CONFLICT")
        s1 = agent_lease.shrink(self.db, "agent-a", r1["token"], [], ["merge:main"])
        self.assertTrue(s1["ok"])
        e2_retry = agent_lease.expand(self.db, "agent-b", r2["token"], [], ["merge:main"])
        self.assertTrue(e2_retry["ok"])

    def test_stale_clean_lease_auto_reclaimed(self) -> None:
        t0 = 1_700_000_000.0
        r1 = agent_lease.acquire(self.db, "agent-dead", "old-task", "worktree", [str(self.wt_a)], [], ttl_sec=60, now=t0)
        self.assertTrue(r1["ok"])
        r2 = agent_lease.acquire(self.db, "agent-new", "new-task", "worktree", [str(self.wt_a)], [], ttl_sec=60, now=t0 + 120)
        self.assertTrue(r2["ok"])
        self.assertEqual(len(r2["reclaimed"]), 1)
        self.assertEqual(r2["reclaimed"][0]["prior_owner"], "agent-dead")

    def test_park_releases_l2_resources_keeps_l1(self) -> None:
        r1 = agent_lease.acquire(self.db, "agent-a", "feat-auth", "worktree", [str(self.wt_a)], ["deploy:prod"])
        p1 = agent_lease.park(self.db, "agent-a", r1["token"], note="awaiting user approval")
        self.assertTrue(p1["ok"])
        self.assertEqual(p1["resources"], [])
        # L2 deploy:prod is now free for another agent
        r2 = agent_lease.acquire(self.db, "agent-b", "hotfix", "resource", [], ["deploy:prod"])
        self.assertTrue(r2["ok"])
        # L1 worktree remains protected while parked
        r3 = agent_lease.acquire(self.db, "agent-c", "steal", "worktree", [str(self.wt_a)], [])
        self.assertFalse(r3["ok"])
        self.assertEqual(r3["conflicts"][0]["reason"], "PARKED")

    def test_checkpoints_append_lock_free(self) -> None:
        cp = agent_lease.checkpoint(self.db, "agent-a", "feat-auth", "VERIFIED", "12/12 tests pass", evidence="sha256:abc")
        self.assertTrue(cp["ok"])
        st = agent_lease.status(self.db)
        self.assertEqual(len(st["checkpoints"]), 1)
        self.assertEqual(st["checkpoints"][0]["status"], "VERIFIED")


class TestLeakAudit(unittest.TestCase):
    def test_detects_solana_keypair_and_home_path_and_email(self) -> None:
        fake_kp = "[" + ",".join(str(i % 256) for i in range(64)) + "]"
        sample = "\n".join(
            [
                f"keypair = {fake_kp}",
                "path = /" + "Users" + "/alice/private/secret.txt",
                "contact = alice.real" + "@" + "gmail.com",
                "safe_contact = dev@example.com",
            ]
        )
        findings = leak_audit.scan_text(sample, "sample.txt")
        rules = {f.rule for f in findings}
        self.assertIn("solana_keypair_array", rules)
        self.assertIn("local_home_path", rules)
        self.assertIn("personal_email", rules)
        # example.com should not trigger personal_email
        email_hits = [f for f in findings if f.rule == "personal_email"]
        self.assertEqual(len(email_hits), 1)

    def test_clean_text_passes(self) -> None:
        clean = "AgentOps Playbook — MIT License. Contact: hello@example.com\n"
        self.assertEqual(leak_audit.scan_text(clean, "README.md"), [])


class TestCleanAgentScript(unittest.TestCase):
    def test_clean_agent_self_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ.copy()
            env["AGENT_CLEAN_HOME"] = str(Path(tmp) / "profile")
            env["AGENT_AUTH_SOURCE"] = str(Path(tmp) / "missing-auth.json")
            res = subprocess.run(
                ["bash", str(ROOT / "tools" / "clean_agent.sh"), "--check"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("[PASS] global memories disabled", res.stdout)
            self.assertIn("[PASS] 0 unrelated MCP servers mounted", res.stdout)


if __name__ == "__main__":
    unittest.main()
