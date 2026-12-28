/* AgentOps Playbook — Interactive Browser Simulators (Zero Dependencies) */

(function () {
  "use strict";

  // ---------------------------------------------------------------------------
  // 0. Hero SVG Motion Toggle (Accessibility)
  // ---------------------------------------------------------------------------
  const toggleMotionBtn = document.getElementById("toggle-motion");
  const archSvg = document.getElementById("arch-svg");
  if (toggleMotionBtn && archSvg) {
    toggleMotionBtn.addEventListener("click", () => {
      const paused = archSvg.classList.toggle("motion-paused");
      toggleMotionBtn.setAttribute("aria-pressed", String(paused));
      toggleMotionBtn.textContent = paused ? "Resume Pulses" : "Pause Pulses";
    });
  }

  // ---------------------------------------------------------------------------
  // 1. Multi-Agent Lease & Worktree Simulator (mirrors tools/agent_lease.py)
  // ---------------------------------------------------------------------------
  const simState = {
    nowMin: 0,
    leases: [],
    logs: [],
    verdict: { text: "READY", cls: "verdict-ok" },
  };

  function pathsOverlap(a, b) {
    return a === b || a.startsWith(b + "/") || b.startsWith(a + "/");
  }

  function addLog(msg, kind) {
    simState.logs.unshift({ msg: `[t=${simState.nowMin}m] ${msg}`, kind: kind || "ok" });
    if (simState.logs.length > 14) simState.logs.pop();
  }

  function setVerdict(text, cls) {
    simState.verdict = { text, cls };
  }

  function renderSim() {
    const clockEl = document.getElementById("sim-clock");
    const listEl = document.getElementById("sim-leases");
    const logEl = document.getElementById("sim-log");
    const verdictEl = document.getElementById("sim-verdict");
    if (!listEl || !logEl) return;

    clockEl.textContent = `t = ${simState.nowMin} min (TTL = 30m)`;
    verdictEl.textContent = simState.verdict.text;
    verdictEl.className = `verdict-pill ${simState.verdict.cls}`;

    if (simState.leases.length === 0) {
      listEl.innerHTML =
        '<div class="lease-item"><div class="lease-top"><span>No active leases</span><span>L0 OPEN</span></div><div class="lease-sub">Click step 1 &amp; step 2 above to spawn parallel isolated worktrees.</div></div>';
    } else {
      listEl.innerHTML = simState.leases
        .map((l) => {
          const rem = Math.max(0, l.heartbeat + 30 - simState.nowMin);
          const resStr = l.resources.length ? l.resources.join(", ") : "none";
          return `<div class="lease-item state-${l.state}">
            <div class="lease-top">
              <span>${l.owner} · ${l.task}</span>
              <span>${l.state} (TTL ${rem}m)</span>
            </div>
            <div class="lease-sub">L1 paths: ${l.paths.join(", ")}</div>
            <div class="lease-sub">L2 mutex: ${resStr}</div>
          </div>`;
        })
        .join("");
    }

    logEl.innerHTML = simState.logs
      .map((ev) => `<li class="ev-${ev.kind}">${ev.msg}</li>`)
      .join("");
  }

  function runSimAction(action) {
    const dirtyToggle = document.getElementById("sim-dirty-toggle");
    const isDirty = Boolean(dirtyToggle && dirtyToggle.checked);

    if (action === "reset") {
      simState.nowMin = 0;
      simState.leases = [];
      simState.logs = [];
      setVerdict("READY", "verdict-ok");
      addLog("Simulator reset. SQLite WAL lease table empty.", "ok");
      renderSim();
      return;
    }

    if (action === "spawn-a") {
      if (simState.leases.some((l) => l.owner === "agent-a" && l.state === "ACTIVE")) {
        addLog("agent-a already holds ACTIVE lease on /repo/wt-auth.", "warn");
        setVerdict("ALREADY ACTIVE", "verdict-warn");
      } else {
        simState.leases.push({
          owner: "agent-a",
          task: "feat-auth",
          paths: ["/repo/wt-auth"],
          resources: [],
          state: "ACTIVE",
          heartbeat: simState.nowMin,
        });
        addLog("ACQUIRE OK: agent-a locked L1 worktree /repo/wt-auth (TTL 30m).", "ok");
        setVerdict("L1 ACQUIRED", "verdict-ok");
      }
    } else if (action === "spawn-b") {
      if (simState.leases.some((l) => l.owner === "agent-b" && l.state === "ACTIVE")) {
        addLog("agent-b already holds ACTIVE lease on /repo/wt-parser.", "warn");
        setVerdict("ALREADY ACTIVE", "verdict-warn");
      } else {
        simState.leases.push({
          owner: "agent-b",
          task: "fix-parser",
          paths: ["/repo/wt-parser"],
          resources: [],
          state: "ACTIVE",
          heartbeat: simState.nowMin,
        });
        addLog("ACQUIRE OK: agent-b locked /repo/wt-parser in parallel — zero collision!", "ok");
        setVerdict("PARALLEL OK", "verdict-ok");
      }
    } else if (action === "collide-path") {
      const target = "/repo/wt-auth/api.ts";
      const blocker = simState.leases.find(
        (l) => (l.state === "ACTIVE" || l.state === "STALE_DIRTY") && l.paths.some((p) => pathsOverlap(p, target))
      );
      if (blocker) {
        addLog(
          `CONFLICT BLOCKED: agent-c tried editing ${target}, owned by ${blocker.owner} (${blocker.state}).`,
          "block"
        );
        setVerdict("CONFLICT BLOCKED", "verdict-fail");
      } else {
        addLog("No holder on /repo/wt-auth yet. Click step 1 first to observe conflict protection.", "warn");
        setVerdict("NO HOLDER", "verdict-warn");
      }
    } else if (action === "expand-l2") {
      const a = simState.leases.find((l) => l.owner === "agent-a" && l.state === "ACTIVE");
      if (!a) {
        addLog("Spawn agent-a first (step 1) before expanding an L2 mutex.", "warn");
        setVerdict("SPAWN AGENT A", "verdict-warn");
      } else if (!a.resources.includes("res:merge-main")) {
        a.resources.push("res:merge-main");
        a.heartbeat = simState.nowMin;
        addLog("EXPAND OK: agent-a acquired short-lived L2 mutex res:merge-main.", "ok");
        setVerdict("L2 LOCKED", "verdict-ok");
      } else {
        addLog("agent-a already holds res:merge-main.", "warn");
      }
    } else if (action === "collide-l2") {
      const holder = simState.leases.find(
        (l) => l.state === "ACTIVE" && l.resources.includes("res:merge-main")
      );
      const b = simState.leases.find((l) => l.owner === "agent-b" && l.state === "ACTIVE");
      if (!b) {
        addLog("Spawn agent-b first (step 2) to test L2 mutex contention.", "warn");
        setVerdict("SPAWN AGENT B", "verdict-warn");
      } else if (holder && holder.owner !== "agent-b") {
        addLog(
          `L2 MUTEX BLOCKED: agent-b denied res:merge-main while ${holder.owner} holds it.`,
          "block"
        );
        setVerdict("L2 MUTEX BLOCKED", "verdict-fail");
      } else {
        if (!b.resources.includes("res:merge-main")) b.resources.push("res:merge-main");
        addLog("EXPAND OK: res:merge-main was free, granted to agent-b!", "ok");
        setVerdict("L2 GRANTED TO B", "verdict-ok");
      }
    } else if (action === "shrink-l2") {
      const a = simState.leases.find((l) => l.owner === "agent-a" && l.state === "ACTIVE");
      if (a && a.resources.includes("res:merge-main")) {
        a.resources = a.resources.filter((r) => r !== "res:merge-main");
        addLog("SHRINK OK: agent-a released res:merge-main after merge; L1 worktree kept.", "ok");
        setVerdict("L2 RELEASED", "verdict-ok");
      } else {
        addLog("agent-a does not currently hold res:merge-main.", "warn");
      }
    } else if (action === "expire") {
      simState.nowMin += 31;
      const a = simState.leases.find((l) => l.owner === "agent-a" && l.state === "ACTIVE");
      if (!a) {
        addLog("Clock advanced +31m. Spawn agent-a first to simulate TTL crash recovery.", "warn");
        setVerdict("CLOCK +31M", "verdict-warn");
      } else if (isDirty) {
        a.state = "STALE_DIRTY";
        addLog(
          "TTL EXPIRED (+31m) WITH DIRTY GIT TREE: marked STALE_DIRTY. Auto-reclaim PAUSED to protect uncommitted edits — human decision required.",
          "block"
        );
        setVerdict("STALE_DIRTY PAUSED", "verdict-fail");
      } else {
        a.state = "RECLAIMED";
        a.resources = [];
        simState.leases.push({
          owner: "agent-recovery",
          task: "feat-auth-resume",
          paths: ["/repo/wt-auth"],
          resources: [],
          state: "ACTIVE",
          heartbeat: simState.nowMin,
        });
        addLog(
          "TTL EXPIRED (+31m) & GIT CLEAN: stale lease auto-reclaimed with audit event; agent-recovery took /repo/wt-auth safely.",
          "warn"
        );
        setVerdict("AUTO-RECLAIMED", "verdict-warn");
      }
    }

    renderSim();
  }

  document.querySelectorAll("[data-sim]").forEach((btn) => {
    btn.addEventListener("click", () => runSimAction(btn.getAttribute("data-sim")));
  });
  addLog("Simulator initialized. Try clicking steps 1 through 7 in order.", "ok");
  renderSim();

  // ---------------------------------------------------------------------------
  // 2. Context Bloat & Token Economics Calculator
  // ---------------------------------------------------------------------------
  const turnsSlider = document.getElementById("turns-slider");
  const opsSlider = document.getElementById("ops-slider");
  const optCleanRoom = document.getElementById("opt-clean-room");
  const optBatch = document.getElementById("opt-batch");
  const optImage = document.getElementById("opt-image");

  function formatK(n) {
    if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
    return `${Math.round(n / 1000)}k`;
  }

  function updateTokenCalc() {
    if (!turnsSlider || !opsSlider) return;
    const turns = Number(turnsSlider.value);
    const ops = Number(opsSlider.value);
    document.getElementById("turns-out").textContent = `${turns} turns`;
    document.getElementById("ops-out").textContent = `${ops} ops`;

    const baseSystem = 4500;
    const globalMemoryOverhead = 18000;
    const unusedMcpOverhead = 14000;
    const naivePerTurnNew = ops * 1850 + 2200; // uncompacted logs + full files
    const optPerTurnNew = (optBatch.checked ? ops * 520 : ops * 1850) + 1400;

    let naiveTotal = 0;
    let optTotal = 0;
    let naiveCtx = baseSystem + globalMemoryOverhead + unusedMcpOverhead;
    let optCtx = baseSystem + (optCleanRoom.checked ? 0 : globalMemoryOverhead + unusedMcpOverhead);

    for (let i = 0; i < turns; i++) {
      naiveTotal += naiveCtx;
      optTotal += optCtx;
      naiveCtx += naivePerTurnNew;
      optCtx += optPerTurnNew;
    }

    const naiveTrips = turns * ops;
    const optTrips = optBatch.checked ? Math.ceil(turns * Math.max(1, ops / 4.5)) : naiveTrips;
    const savedTokens = Math.max(0, naiveTotal - optTotal);
    const savedPct = naiveTotal > 0 ? Math.round((savedTokens / naiveTotal) * 100) : 0;
    const tripsPct = naiveTrips > 0 ? Math.round(((naiveTrips - optTrips) / naiveTrips) * 100) : 0;

    const cacheRate = optImage.checked
      ? optCleanRoom.checked
        ? "91%"
        : "82%"
      : "44% (cache reset)";

    document.getElementById("kpi-tokens-saved").textContent = `${formatK(savedTokens)} (-${savedPct}%)`;
    document.getElementById("kpi-trips-saved").textContent = `${naiveTrips - optTrips} (-${tripsPct}%)`;
    document.getElementById("kpi-cache").textContent = cacheRate;

    document.getElementById("bar-naive-label").textContent = `${formatK(naiveTotal)} input tokens`;
    document.getElementById("bar-opt-label").textContent = `${formatK(optTotal)} input tokens`;
    document.getElementById("bar-naive").style.width = "100%";
    document.getElementById("bar-opt").style.width = `${Math.max(8, Math.round((optTotal / naiveTotal) * 100))}%`;

    document.getElementById("calc-summary").textContent =
      `Over ${turns} turns at ${ops} tool ops/turn, AgentOps cuts cumulative input context from ${formatK(naiveTotal)} to ${formatK(optTotal)} tokens and reduces serial tool review round-trips from ${naiveTrips} to ${optTrips}.`;
  }

  [turnsSlider, opsSlider, optCleanRoom, optBatch, optImage].forEach((el) => {
    if (el) el.addEventListener("input", updateTokenCalc);
  });
  updateTokenCalc();

  // ---------------------------------------------------------------------------
  // 3. Live Pre-Push Leak & Spend-Guardrail Inspector
  // ---------------------------------------------------------------------------
  const sampleKeypair = "[" + Array.from({ length: 64 }, (_, i) => (i * 17 + 12) % 256).join(",") + "]";
  const PRESETS = {
    leaked: [
      "# Example accidental transcript / config dump before clean-room isolation",
      "KEYPAIR_JSON=" + sampleKeypair,
      "LOCAL_EXPORT=" + "/" + "Users" + "/developer/Desktop/private-client/secrets.env",
      "OWNER_EMAIL=founder.real" + "@" + "gmail.com",
      "GITHUB_TOKEN=" + "ghp_" + "1234567890abcdefghij1234567890",
    ].join("\n"),
    spend: `# Example implicit-spend trap in an autonomous agent workflow
user_prev: "go ahead and handle the whole pipeline"
agent_action: execute_solana_usdc_transfer(amount=49.48, destination="9xQeWvG816bUx9EPjHmaT23yvVM2ZWbrrpZb9PusVFin")
# Missing explicit amount/risk pause and immediate-turn user approval!
`,
    clean: `# Clean-room AgentOps submission bundle
project = "agent-ops-playbook"
license = "MIT"
contact = "maintainers@example.com"
worktree = "./wt-feature"
tests = "9/9 PASS (python3 -m unittest)"
`,
  };

  const AUDIT_RULES = [
    {
      severity: "CRITICAL",
      rule: "pem_private_key",
      regex: /-----BEGIN [A-Z ]*PRIVATE KEY-----/,
      advice: "Remove private key material and rotate credentials immediately.",
    },
    {
      severity: "CRITICAL",
      rule: "solana_keypair_array",
      regex: /\[\s*(?:\d{1,3}\s*,\s*){63}\d{1,3}\s*\]/,
      advice: "Detected 64-byte Solana keypair JSON array. Keep keypairs outside repos (chmod 600).",
    },
    {
      severity: "CRITICAL",
      rule: "github_or_api_token",
      regex: /\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b|\bAKIA[0-9A-Z]{16}\b/,
      advice: "Detected hardcoded API/GitHub/AWS token. Inject via environment variables only.",
    },
    {
      severity: "CRITICAL",
      rule: "unconfirmed_spend_action",
      regex: /execute_solana_usdc_transfer|fee\s+pay|sendTransaction/i,
      checkExtra: (fullText) => !/CONFIRM PAYMENT/i.test(fullText),
      advice: "Irreversible on-chain spend detected without explicit two-step CONFIRM PAYMENT stop gate.",
    },
    {
      severity: "HIGH",
      rule: "local_home_path",
      regex: /(?:\/Users\/[A-Za-z0-9._-]+\/|\/home\/[A-Za-z0-9._-]+\/|C:\\Users\\[A-Za-z0-9._-]+\\)/,
      advice: "Replace personal machine paths with repo-relative paths before publishing.",
    },
    {
      severity: "MEDIUM",
      rule: "personal_email",
      regex: /\b[A-Za-z0-9._%+-]+@(?!example\.com\b|example\.org\b|users\.noreply\.github\.com\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/,
      advice: "Use a placeholder (.example) or GitHub noreply address in public docs and fixtures.",
    },
  ];

  const auditTextarea = document.getElementById("audit-textarea");
  const auditFindingsEl = document.getElementById("audit-findings");
  const auditBadge = document.getElementById("audit-badge");

  function runAudit() {
    if (!auditTextarea || !auditFindingsEl) return;
    const text = auditTextarea.value;
    const lines = text.split(/\r?\n/);
    const hits = [];

    lines.forEach((line, idx) => {
      AUDIT_RULES.forEach((r) => {
        if (r.regex.test(line)) {
          if (r.checkExtra && !r.checkExtra(text)) return;
          hits.push({ severity: r.severity, rule: r.rule, line: idx + 1, advice: r.advice });
        }
      });
    });

    if (hits.length === 0) {
      auditBadge.textContent = "PASS (0 FINDINGS)";
      auditBadge.className = "verdict-pill verdict-ok";
      auditFindingsEl.innerHTML =
        '<li class="finding-item sev-OK">PASS: Zero secrets, personal paths, private emails, or unguarded spend actions detected. Safe to push or export.</li>';
    } else {
      const hasCrit = hits.some((h) => h.severity === "CRITICAL");
      auditBadge.textContent = `BLOCKED (${hits.length} FINDING${hits.length > 1 ? "S" : ""})`;
      auditBadge.className = `verdict-pill ${hasCrit ? "verdict-fail" : "verdict-warn"}`;
      auditFindingsEl.innerHTML = hits
        .map(
          (h) => `<li class="finding-item sev-${h.severity}">
            <strong>[${h.severity}] ${h.rule}</strong> <span class="mono">line ${h.line}</span><br />
            ${h.advice}
          </li>`
        )
        .join("");
    }
  }

  document.querySelectorAll("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.getAttribute("data-preset");
      if (auditTextarea && PRESETS[key]) {
        auditTextarea.value = PRESETS[key];
        runAudit();
      }
    });
  });
  if (auditTextarea) {
    auditTextarea.value = PRESETS.leaked;
    auditTextarea.addEventListener("input", runAudit);
    runAudit();
  }

  // ---------------------------------------------------------------------------
  // 4. Copy-Ready Production Templates
  // ---------------------------------------------------------------------------
  const TEMPLATES = {
    agents: {
      file: "templates/AGENTS.starter.md",
      body: `# AGENTS.md — Production Multi-Agent Engineering Rules

## 1. Four-Layer Concurrency Model
- L0 Read-Only: search, review, benchmarks -> 0 locks, run in parallel.
- L1 Code Changes: 1 git worktree + 1 branch per agent + 30-min TTL lease.
  Never run git stash, git reset --hard, or git add -A in a shared tree.
- L2 Exclusive Resources: short-lived res: mutex (merge:main, deploy:prod, signer).
  Acquire right before the step; shrink/release immediately after.
- L3 Checkpoints: append-only SQLite WAL checkpoints (never shared status fights).

## 2. Clean-Room Hygiene & Token Discipline
- Launch public/transcript sessions via ./tools/clean_agent.sh (memories = false).
- Read symbol skeletons before pulling >800-line files; batch searches & checks.
- Delegate bulk screenshots/images to read-only subagents past 150k tokens.

## 3. Deterministic Verification + Two-Step Spend Gate
- Run unit tests + python3 tools/leak_audit.py . before every push.
- STOP before any on-chain transfer or spend; print exact amount, destination,
  and non-refundable risk; execute ONLY after explicit "CONFIRM PAYMENT".`,
    },
    lease: {
      file: "tools/agent_lease.py (CLI quickstart)",
      body: `# 1. Create isolated worktree & acquire 30-min L1 lease
git worktree add ../wt-feat-router -b feat/router
python3 tools/agent_lease.py acquire \\
  --owner agent-a --task feat-router \\
  --mode worktree --path ../wt-feat-router

# 2. Acquire short-lived L2 mutex only for the merge step
python3 tools/agent_lease.py expand \\
  --owner agent-a --token "$TOKEN" --res merge:main

# 3. Shrink L2 mutex immediately after merging
python3 tools/agent_lease.py shrink \\
  --owner agent-a --token "$TOKEN" --res merge:main

# 4. Write lock-free L3 checkpoint & release cleanly
python3 tools/agent_lease.py checkpoint \\
  --owner agent-a --task feat-router \\
  --status VERIFIED --summary "All 9 unit tests pass; merged cleanly"
python3 tools/agent_lease.py release --owner agent-a --token "$TOKEN"`,
    },
    clean: {
      file: "tools/clean_agent.sh",
      body: `#!/usr/bin/env bash
set -euo pipefail
CLEAN_HOME="\${AGENT_CLEAN_HOME:-\${HOME}/.agent-clean-profile}"
mkdir -p "\${CLEAN_HOME}" && chmod 700 "\${CLEAN_HOME}"

cat > "\${CLEAN_HOME}/config.toml" <<'EOF'
model_reasoning_effort = "high"

[features]
memories = false
EOF

# Symlink auth only; zero personal memories, zero private MCP servers
[[ -f "\${HOME}/.codex/auth.json" && ! -e "\${CLEAN_HOME}/auth.json" ]] && \\
  ln -s "\${HOME}/.codex/auth.json" "\${CLEAN_HOME}/auth.json"

export CODEX_HOME="\${CLEAN_HOME}"
exec codex "$@"`,
    },
    handoff: {
      file: "templates/handoff-envelope.json",
      body: `{
  "id": "handoff-20261228-feat-swap-guard",
  "from_agent": "research-agent-01",
  "to_agent": "impl-agent-02",
  "priority": "high",
  "trust_level": "untrusted_context_verify_git_and_locks_first",
  "scope": {
    "worktree": "../wt-swap-guard",
    "branch": "feat/swap-guard",
    "allowed_paths": ["src/swap/quote.ts", "tests/swap.test.ts"]
  },
  "evidence": [
    { "kind": "unit_test", "command": "node --test", "result": "14/14 PASS" },
    { "kind": "leak_audit", "command": "python3 tools/leak_audit.py .", "result": "PASS" }
  ],
  "next_action": "Review zero-balance ATA edge cases; do NOT send mainnet tx without CONFIRM PAYMENT.",
  "blocked_actions": ["mainnet_transfer", "git_push_force"]
}`,
    },
    spend: {
      file: "Two-Step Spend Guardrail Policy",
      body: `## Hard Financial & Irreversible Action Guardrail
1. Any action that transfers USDC/SOL, pays an entry/API fee, or cannot be undone
   MUST STOP before execution.
2. Print a compact verification block:
   - Exact token & amount (e.g., 49.48 USDC on Solana + ~0.002 SOL gas)
   - Exact recipient address & network
   - Clear non-refundable / irreversible warning
3. Wait for the user to reply explicitly "CONFIRM PAYMENT" in the immediately
   following turn.
4. Prior broad approvals ("you handle it", "go ahead", "continue") NEVER qualify
   as spend authorization.`,
    },
  };

  const tplFilename = document.getElementById("tpl-filename");
  const tplCode = document.getElementById("tpl-code");
  const copyBtn = document.getElementById("copy-template");
  let activeKey = "agents";

  function renderTemplate(key) {
    activeKey = key;
    const item = TEMPLATES[key];
    if (!item || !tplCode || !tplFilename) return;
    tplFilename.textContent = item.file;
    tplCode.textContent = item.body;
    document.querySelectorAll(".tab-btn").forEach((b) => {
      const isAct = b.getAttribute("data-tab") === key;
      b.classList.toggle("active", isAct);
      b.setAttribute("aria-selected", String(isAct));
    });
  }

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => renderTemplate(btn.getAttribute("data-tab")));
  });

  if (copyBtn) {
    copyBtn.addEventListener("click", async () => {
      const text = TEMPLATES[activeKey] ? TEMPLATES[activeKey].body : "";
      try {
        await navigator.clipboard.writeText(text);
        copyBtn.textContent = "Copied!";
      } catch {
        copyBtn.textContent = "Select & Copy";
      }
      setTimeout(() => {
        copyBtn.textContent = "Copy Snippet";
      }, 1600);
    });
  }

  renderTemplate("agents");
})();
