# ════════════════════════════════════════════════════════════
# devmenu — Makefile
# Usage : make <cible>
# ════════════════════════════════════════════════════════════

PYTHON  := python
PIP     := pip
PYTEST  := pytest
RUFF    := ruff
MYPY    := mypy
BUILD   := $(PYTHON) -m build
TWINE   := twine

SRC     := src/devmenu
TESTS   := tests
DIST    := dist

.DEFAULT_GOAL := help

.PHONY: help install install-all dev lint format typecheck test test-fast \
        build clean publish publish-test check validate bump-patch bump-minor bump-major

# ── Aide ──────────────────────────────────────────────────────────────────
help:
	@echo ""
	@echo "  devmenu — commandes disponibles"
	@echo ""
	@echo "  Setup"
	@echo "    make install        Installe devmenu (runtime seul)"
	@echo "    make install-all    Installe devmenu + toutes les features optionnelles"
	@echo "    make dev            Installe l'environnement de développement complet"
	@echo ""
	@echo "  Qualité"
	@echo "    make lint           Vérifie le code (ruff)"
	@echo "    make format         Formate le code (ruff format)"
	@echo "    make typecheck      Vérifie les types (mypy)"
	@echo "    make test           Lance tous les tests avec coverage"
	@echo "    make test-fast      Tests sans coverage (plus rapide)"
	@echo "    make check          lint + typecheck + test (CI complet)"
	@echo ""
	@echo "  Packaging"
	@echo "    make build          Construit les artefacts dist/ (wheel + sdist)"
	@echo "    make publish        Publie sur PyPI (nécessite PYPI_TOKEN)"
	@echo "    make publish-test   Publie sur TestPyPI"
	@echo "    make clean          Supprime les artefacts temporaires"
	@echo ""
	@echo "  Versioning"
	@echo "    make bump-patch     1.0.0 → 1.0.1"
	@echo "    make bump-minor     1.0.0 → 1.1.0"
	@echo "    make bump-major     1.0.0 → 2.0.0"
	@echo ""

# ── Setup ─────────────────────────────────────────────────────────────────
install:
	$(PIP) install -e .

install-all:
	$(PIP) install -e ".[all]"

dev:
	$(PIP) install -e ".[dev,all]"
	@echo "✅ Environnement de dev prêt."
	@echo "   Lancer les tests : make test"

# ── Qualité ───────────────────────────────────────────────────────────────
lint:
	$(RUFF) check $(SRC) $(TESTS)

format:
	$(RUFF) format $(SRC) $(TESTS)
	$(RUFF) check --fix $(SRC) $(TESTS)

typecheck:
	$(MYPY) $(SRC)

test:
	$(PYTEST) $(TESTS) --cov=$(SRC) --cov-report=term-missing --cov-report=html

test-fast:
	$(PYTEST) $(TESTS) -x -q

# Pipeline CI complet — échoue dès la première erreur
check: lint typecheck test
	@echo ""
	@echo "✅ Tous les checks passent."

# ── Validation de config (feature devmenu) ────────────────────────────────
validate:
	$(PYTHON) -m devmenu --validate

dump-config:
	$(PYTHON) -m devmenu --dump-effective-config

# ── Packaging ─────────────────────────────────────────────────────────────
build: clean
	$(BUILD)
	@echo ""
	@echo "✅ Artefacts générés dans dist/ :"
	@ls -lh $(DIST)/

clean:
	rm -rf $(DIST)/ build/ *.egg-info src/*.egg-info
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true

publish: build
	@test -n "$(PYPI_TOKEN)" || (echo "❌ PYPI_TOKEN non défini" && exit 1)
	$(TWINE) upload --username __token__ --password $(PYPI_TOKEN) $(DIST)/*
	@echo "✅ Publié sur PyPI."

publish-test: build
	@test -n "$(PYPI_TOKEN)" || (echo "❌ PYPI_TOKEN non défini" && exit 1)
	$(TWINE) upload --repository testpypi \
		--username __token__ --password $(PYPI_TOKEN) $(DIST)/*
	@echo "✅ Publié sur TestPyPI."

# ── Versioning ────────────────────────────────────────────────────────────
# Incrémente la version dans pyproject.toml et src/devmenu/__init__.py,
# crée un commit + tag git.
_bump:
	@test -n "$(PART)" || (echo "Usage interne : PART=patch|minor|major" && exit 1)
	@OLD=$$(grep '^version' pyproject.toml | head -1 | grep -oE '[0-9]+\.[0-9]+\.[0-9]+'); \
	MAJOR=$$(echo $$OLD | cut -d. -f1); \
	MINOR=$$(echo $$OLD | cut -d. -f2); \
	PATCH=$$(echo $$OLD | cut -d. -f3); \
	if   [ "$(PART)" = "major" ]; then NEW="$$((MAJOR+1)).0.0"; \
	elif [ "$(PART)" = "minor" ]; then NEW="$$MAJOR.$$((MINOR+1)).0"; \
	else                                NEW="$$MAJOR.$$MINOR.$$((PATCH+1))"; fi; \
	sed -i.bak "s/^version *= *\"$$OLD\"/version = \"$$NEW\"/" pyproject.toml && rm pyproject.toml.bak; \
	sed -i.bak "s/__version__ *= *\"$$OLD\"/__version__ = \"$$NEW\"/" src/devmenu/__init__.py && rm src/devmenu/__init__.py.bak 2>/dev/null || true; \
	git add pyproject.toml src/devmenu/__init__.py; \
	git commit -m "chore: bump version $$OLD → $$NEW"; \
	git tag -a "v$$NEW" -m "Release v$$NEW"; \
	echo "✅ Version $$OLD → $$NEW (commit + tag v$$NEW créés)"

bump-patch: PART=patch
bump-patch: _bump

bump-minor: PART=minor
bump-minor: _bump

bump-major: PART=major
bump-major: _bump