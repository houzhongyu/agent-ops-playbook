#!/usr/bin/env python3
"""
leak_audit.py — Zero-dependency pre-push & pre-submission hygiene scanner.

Scans repositories, agent transcripts, or bundle directories for:
  - Solana keypair JSON byte arrays (64 integers in 0..255)
  - API keys & tokens (GitHub PATs, OpenAI/Anthropic/AWS/generic Bearer secrets)
  - PEM private key blocks
  - Absolute local home paths (/Users/<name>/..., /home/<name>/..., C:\\Users\\...)
  - Non-example personal email addresses
  - Stray global memory/system prompt markers

Exits 0 if clean, 1 if any finding is detected.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, asdict
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".agentops"}
BINARY_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".mp4", ".mov", ".zip", ".gz", ".pdf", ".woff2"}

RULES: list[tuple[str, str, re.Pattern[str]]] = [
    ("CRITICAL", "pem_private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("CRITICAL", "solana_keypair_array", re.compile(r"\[\s*(?:\d{1,3}\s*,\s*){63}\d{1,3}\s*\]")),
    ("CRITICAL", "github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("CRITICAL", "openai_or_anthropic_key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("CRITICAL", "aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("HIGH", "local_home_path", re.compile(r"(?:/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|C:\\\\Users\\\\[A-Za-z0-9._-]+\\\\)")),
    ("MEDIUM", "personal_email", re.compile(r"\b[A-Za-z0-9._%+-]+@(?!example\.com\b|example\.org\b|users\.noreply\.github\.com\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("MEDIUM", "global_memory_leak", re.compile(r"^##\s+Personal\s+Memory\b|<user_" + r"global_secrets>", re.I)),
]


@dataclass
class Finding:
    severity: str
    rule: str
    file: str
    line: int
    excerpt: str


def scan_text(text: str, rel_file: str) -> list[Finding]:
    findings: list[Finding] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for severity, rule_name, pattern in RULES:
            m = pattern.search(line)
            if m:
                snippet = line.strip()
                if len(snippet) > 96:
                    snippet = snippet[:93] + "..."
                findings.append(Finding(severity, rule_name, rel_file, lineno, snippet))
    return findings


def scan_path(root: Path, ignore_paths: set[str] | None = None) -> list[Finding]:
    ignore = ignore_paths or set()
    findings: list[Finding] = []
    if root.is_file():
        files = [root]
        base = root.parent
    else:
        base = root
        files = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fn in filenames:
                p = Path(dirpath) / fn
                if p.suffix.lower() in BINARY_EXTS:
                    continue
                files.append(p)

    for fp in sorted(files):
        rel = str(fp.relative_to(base)) if base != fp else fp.name
        if rel in ignore:
            continue
        try:
            text = fp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        findings.extend(scan_text(text, rel))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan repo or transcript bundle for leaked secrets, paths, or private context.")
    parser.add_argument("target", type=Path, help="File or directory to audit")
    parser.add_argument("--ignore", action="append", default=[], help="Relative file path to skip")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    args = parser.parse_args(argv)

    findings = scan_path(args.target, set(args.ignore))
    payload = {
        "ok": len(findings) == 0,
        "target": str(args.target),
        "finding_count": len(findings),
        "findings": [asdict(f) for f in findings],
    }

    if args.as_json:
        print(json.dumps(payload, indent=2))
    else:
        if not findings:
            print(f"PASS: 0 hygiene findings in {args.target}")
        else:
            print(f"FAIL: {len(findings)} hygiene finding(s) in {args.target}")
            for f in findings:
                print(f"  [{f.severity}] {f.rule} @ {f.file}:{f.line} -> {f.excerpt}")

    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())
