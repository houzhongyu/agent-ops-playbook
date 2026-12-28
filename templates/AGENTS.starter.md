# AGENTS.md — Production Multi-Agent Engineering Rules (Starter)

> Drop this file into your repository root. It prevents git collisions across concurrent agents,
> enforces deterministic verification before claiming success, and protects funds/production state
> behind explicit two-step human approval.

## 1. Four-Layer Concurrency Model
- **L0 (Read-Only)**: Code search, reviews, benchmarks, and API status checks require **zero locks**. Run them in parallel.
- **L1 (Code Changes)**: Create an isolated `git worktree` and dedicated branch per concurrent agent (`git worktree add ../wt-<task> -b feat/<task>`). Acquire a 30-minute TTL lease (`python3 tools/agent_lease.py acquire --mode worktree --path <wt>`). Never run `git stash`, `git reset --hard`, or `git add -A` in a shared tree.
- **L2 (Exclusive Resources)**: Merging to `main`, deploying to production, flashing hardware, or signing on-chain transactions requires a short-lived global `res:` lock (`--res merge:main`, `--res deploy:prod`, `--res signer:mainnet`). Shrink/release immediately after the step completes.
- **L3 (Append-Only Checkpoints)**: Write structured per-task checkpoints (`agent_lease.py checkpoint`) instead of editing one shared status file from multiple agents.

## 2. Clean-Room Context & Token Hygiene
- Launch public-repo or transcript-audited sessions inside a clean-room profile (`./tools/clean_agent.sh`) with personal global memories and unrelated MCP servers disabled.
- Batch searches, edits, and shell checks instead of serial one-file round-trips. Read symbol skeletons before pulling full 1,000+ line files.
- Past ~150k tokens (or for bulk UI/screenshot audits), delegate image inspection to a fresh read-only subagent returning text-only findings to preserve prompt-cache hit rate.

## 3. Deterministic Verification Before Shipping
- Never mark a task complete without running automated unit tests and boundary checks in a reproducible environment (`--network none` where applicable).
- Run `python3 tools/leak_audit.py .` before every `git push` or public bundle export. Zero findings required.

## 4. Two-Step Explicit Spend & Irreversible Action Guardrail
- Before ANY on-chain transfer, paid API call, fee payment, or irreversible production action:
  1. **STOP** and print exact token amount, network, destination address, and non-refundable risk.
  2. Require an **explicit confirmation in the immediately following user message** (e.g., `"CONFIRM PAYMENT"`). Earlier broad instructions like `"go ahead"` or `"handle it"` NEVER count as spend authorization.
