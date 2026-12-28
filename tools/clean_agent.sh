#!/usr/bin/env bash
# clean_agent.sh — Launch an AI coding CLI in a zero-leak clean-room profile.
#
# Symlinks only the authentication file while stripping personal global memories,
# unrelated MCP servers, and conflicting global rules.
#
# Usage:
#   ./tools/clean_agent.sh --check          # Verify isolation without launching
#   ./tools/clean_agent.sh -- <agent-args>  # Launch codex inside clean profile

set -euo pipefail

CLEAN_HOME="${AGENT_CLEAN_HOME:-${HOME}/.agent-clean-profile}"
SOURCE_AUTH="${AGENT_AUTH_SOURCE:-${HOME}/.codex/auth.json}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STARTER_AGENTS="${SCRIPT_DIR}/../templates/AGENTS.starter.md"

init_profile() {
  mkdir -p "${CLEAN_HOME}"
  chmod 700 "${CLEAN_HOME}"

  cat > "${CLEAN_HOME}/config.toml" <<'EOF'
# Clean-room agent profile: zero personal memories, zero unrelated MCP servers
model_reasoning_effort = "high"

[features]
memories = false
EOF

  if [[ -f "${STARTER_AGENTS}" && ! -f "${CLEAN_HOME}/AGENTS.md" ]]; then
    cp "${STARTER_AGENTS}" "${CLEAN_HOME}/AGENTS.md"
  fi

  if [[ -f "${SOURCE_AUTH}" && ! -e "${CLEAN_HOME}/auth.json" ]]; then
    ln -s "${SOURCE_AUTH}" "${CLEAN_HOME}/auth.json"
  fi
}

self_check() {
  init_profile
  local status=0
  echo "Clean-room profile: ${CLEAN_HOME}"
  if grep -q 'memories = false' "${CLEAN_HOME}/config.toml"; then
    echo "  [PASS] global memories disabled"
  else
    echo "  [FAIL] memories flag missing"
    status=1
  fi
  if ! grep -qi 'mcp_servers' "${CLEAN_HOME}/config.toml"; then
    echo "  [PASS] 0 unrelated MCP servers mounted"
  else
    echo "  [FAIL] MCP server config detected"
    status=1
  fi
  if [[ -f "${CLEAN_HOME}/AGENTS.md" ]]; then
    echo "  [PASS] scoped AGENTS.md present"
  else
    echo "  [WARN] AGENTS.md not copied"
  fi
  return "${status}"
}

if [[ "${1:-}" == "--check" ]]; then
  self_check
  exit $?
fi

init_profile
export CODEX_HOME="${CLEAN_HOME}"
exec codex "$@"
