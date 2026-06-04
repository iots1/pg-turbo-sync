# pg-turbo-sync — developer tasks
# Usage: `make help`

PYTHON      ?= python3.12
VENV        ?= .venv
BIN          = $(VENV)/bin
PY           = $(BIN)/python
PIP          = $(BIN)/pip

.DEFAULT_GOAL := help
.PHONY: help venv install run dev watch test lint format typecheck check clean check-tk

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

check-tk: ## Verify _tkinter is available (macOS: brew install python-tk@3.12)
	@$(PY) -c "import _tkinter" 2>/dev/null || { \
		echo ""; \
		echo "  ERROR: _tkinter not found. Tkinter is not bundled with Homebrew Python."; \
		echo "  Fix:   brew install python-tk@3.12"; \
		echo ""; \
		exit 1; \
	}

venv: ## Create the Python 3.12 virtual environment
	$(PYTHON) -m venv $(VENV)
	$(PY) -m pip install --upgrade pip

install: venv ## Install the project with dev dependencies (editable)
	$(PIP) install -e ".[dev]"

run: check-tk ## Launch the application
	$(PY) -m pg_turbo_sync

dev watch: check-tk ## Run the app with hot reload (restarts on src/ changes)
	$(BIN)/watchmedo auto-restart \
		--directory=src --pattern="*.py" --recursive \
		-- $(PY) -m pg_turbo_sync

test: ## Run the unit test suite with coverage
	$(BIN)/pytest

lint: ## Lint with ruff
	$(BIN)/ruff check src tests

format: ## Auto-format with ruff
	$(BIN)/ruff format src tests
	$(BIN)/ruff check --fix src tests

typecheck: ## Static type-check with mypy
	$(BIN)/mypy

check: lint typecheck test ## Run lint + typecheck + tests

clean: ## Remove caches and build artifacts
	rm -rf build dist *.egg-info .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
