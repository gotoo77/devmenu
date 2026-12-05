#!/usr/bin/env bash

set -euo pipefail

MODE="${1:-full}"

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "🚀 DevMenu — Pipeline Qualité"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "Mode: $MODE"

step() {
  echo -e "\n👉 $1"
}

ok() {
  echo "✅ $1"
}

warn() {
  echo "⚠️  $1"
}

fail() {
  echo "❌ $1"
  exit 1
}

activate_venv() {
  step "Activation venv"
  if [ -f ".venv/bin/activate" ]; then
    # shellcheck disable=SC1091
    source .venv/bin/activate
  else
    fail "Environnement virtuel introuvable (.venv)"
  fi
  ok "venv actif"
}

run_lint() {
  step "Lint (ruff)"
  ruff check src/devmenu tests
  ok "lint OK"
}

run_mypy() {
  step "Type checking (mypy)"
  if mypy src/; then
    ok "mypy OK"
  else
    warn "mypy a signalé des erreurs (non bloquant)"
  fi
}

run_tests_cov() {
  step "Tests + Coverage"
  pytest -v --cov=devmenu --cov-report=term-missing
  ok "tests + coverage OK"
}

run_build() {
  step "Build package"
  python -m build
  ok "build OK"
}

run_smoke() {
  step "Smoke test CLI"
  if python -m devmenu.main --help; then
    ok "CLI OK"
  else
    warn "Smoke test CLI en échec (non bloquant)"
  fi
}

activate_venv
run_lint

case "$MODE" in
  fast)
    step "Tests"
    pytest -v
    ok "tests OK"
    ;;
  full)
    run_mypy
    run_tests_cov
    run_build
    run_smoke
    ;;
  *)
    fail "Mode inconnu: $MODE (utilise: fast | full)"
    ;;
esac

echo -e "\n🎉 Pipeline terminé avec succès"