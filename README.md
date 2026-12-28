# AgentOps Playbook — Running Parallel AI Coding Agents Safely at Zero-Leak Speed

> Built & open-sourced for **Superteam Ukraine (`@SuperteamUA`) — AI in Action: Share Your Workflows, Strategies & Setups**.
>
> **Live Interactive Playbook & Simulators:** https://houzhongyu.github.io/agent-ops-playbook/

Running one AI coding assistant is easy. Running **three to five autonomous AI coding agents concurrently** across real software and Solana projects breaks down fast: agents clobber each other's git branches, global memory files bloat prompts by 15,000–40,000 tokens and leak unrelated project data, serial tool loops wreck latency, and vague approvals risk irreversible on-chain spends.

**AgentOps Playbook** distills five battle-tested engineering workflows into a **zero-dependency CLI toolkit** (Python 3.10+ stdlib & Bash), **drop-in templates**, and a **live browser workbench** you can replicate in 2 minutes.

---

## Quickstart (60 Seconds)

```bash
git clone https://github.com/houzhongyu/agent-ops-playbook.git
cd agent-ops-playbook

# 1. Run the full test suite (no third-party packages required)
python3 -m unittest discover -s tests -v

# 2. Verify clean-room profile isolation
chmod +x tools/clean_agent.sh
AGENT_CLEAN_HOME=/tmp/demo-clean-profile ./tools/clean_agent.sh --check

# 3. Acquire a worktree lease (L1) and expand an exclusive merge lock (L2)
python3 tools/agent_lease.py acquire --owner agent-a --task feat-ui --mode worktree --path .
python3 tools/agent_lease.py status

# 4. Run the zero-leak pre-push hygiene gate
python3 tools/leak_audit.py .
```

---

## The Five Field-Tested Workflows

| # | Workflow | Real Failure It Prevents | Shipped Tool / Template |
|---|---|---|---|
| **01** | **Four-Layer Concurrency & Worktree Leases** | Concurrent agents overwriting each other's branches, dirty builds, or zombie locks after crashes | [`tools/agent_lease.py`](./tools/agent_lease.py) |
| **02** | **Clean-Room Agent Profiles & Zero-Leak Gate** | Global memories/MCPs silently leaking personal paths, keys, or unrelated rules into prompts & public bundles | [`tools/clean_agent.sh`](./tools/clean_agent.sh), [`tools/leak_audit.py`](./tools/leak_audit.py) |
| **03** | **Batched Tool Routing & Token Economics** | Serial file reads/edits multiplying cloud review latency and breaking prompt caches past 150k tokens | [`templates/AGENTS.starter.md`](./templates/AGENTS.starter.md) + Interactive Calculator |
| **04** | **Deterministic Verification & Two-Step Spend Guardrail** | Agents declaring broken code "fixed" or executing irreversible Solana USDC transfers off vague prior approvals | [`templates/AGENTS.starter.md`](./templates/AGENTS.starter.md) + Live Policy Lab |
| **05** | **Structured Untrusted Handoffs & Crash Checkpoints** | Context loss or blind trust when handing work between research, coding, and review sessions | [`templates/handoff-envelope.json`](./templates/handoff-envelope.json) |

---

## Architecture Overview

```text
  [ L0 Read-Only ]  Parallel search / review / benchmarks          (0 locks)
         │
         ▼
  [ L1 Worktrees ]  git worktree per agent + 30-min SQLite TTL     (agent_lease.py)
         │
         ▼
  [ L2 Mutexes   ]  Short-lived res:merge / res:deploy / res:sign  (expand -> shrink)
         │
         ▼
  [ Hygiene Gate ]  Clean-room profile + leak_audit.py + tests     (0 findings)
         │
         ▼
  [ Spend Gate   ]  Exact amount + address -> explicit human ACK   (two-step stop)
```

---

## Live Interactive Demos (Zero Backend, Static HTML/JS)

Open https://houzhongyu.github.io/agent-ops-playbook/ to try four real client-side tools:
1. **Multi-Agent Lease & Worktree Simulator** — spawn parallel agents, trigger L1/L2 collisions, fast-forward 31 minutes to test stale-lease auto-reclaim vs. dirty-worktree protection.
2. **Context Bloat & Token Economics Lab** — interactively model how clean-room profiles, batched tool calls, and image offloading change 20-turn context cost and latency.
3. **Pre-Push Leak & Spend-Guardrail Auditor** — test secret, Solana keypair array, local-path, and implicit-spend-approval detection live in the browser.
4. **Copy-Ready Production Template Library** — one-click copy for `AGENTS.starter.md`, `clean_agent.sh`, `agent_lease.py` commands, and `handoff-envelope.json`.

### Screenshots (Live 1440×900 Captures)

![AgentOps Playbook Hero & Control Plane](./screenshots/01-hero-architecture.png)

![Multi-Agent Worktree & TTL Lease Simulator](./screenshots/02-lease-simulator.png)

![Pre-Push Leak & Spend-Guardrail Inspector](./screenshots/03-leak-auditor.png)

---

## Attribution

Created for **Superteam Ukraine (`@SuperteamUA`)** — *AI in Action: Share Your Workflows, Strategies & Setups* on Superteam Earn. Released under the [MIT License](./LICENSE).
