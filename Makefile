# Developer entry points. `make check` runs everything that can run locally: lint, type check
# and tests. hassfest needs Docker and runs only in the pipeline.

UV ?= uv
# --locked fails instead of silently updating uv.lock; run `uv lock` after editing pyproject.toml.
RUN := $(UV) run --locked

# Never descend into the virtualenv, agent worktrees, runtime state or Git's own directory.
PRUNE := -path ./.git -prune -o -path ./.venv -prune -o -path ./.claude -prune -o -path ./data -prune -o

# mypy strict: only directories that exist.
# ops/ (the `cave` tool, Python 3.11+, standard library only) has its own mypy run with
# `--python-version 3.11`; see the note in pyproject.toml.
# A directory counts once it holds Python files: `./cave init` creates an empty tools/ (the
# mount source for Home Assistant), and mypy refuses a directory without any.
TYPED_DIRS := custom_components $(foreach dir,sim tools security,$(if $(shell find $(dir) -name '*.py' -print -quit 2>/dev/null),$(dir)))
COV_ARGS := $(addprefix --cov=,$(TYPED_DIRS)) --cov=cave_ops
# The tests run in parallel (pytest-xdist), in PYTEST_WORKERS processes: `logical`, the default,
# is one per logical CPU; a number sets the count; 0 runs every test in the pytest process itself.
# worksteal: a worker that runs out of tests takes some from a busy one, so that a file of long
# tests does not keep one worker busy at the end. Coverage is combined from every worker.
PYTEST_WORKERS ?= logical
XDIST_ARGS := -n $(PYTEST_WORKERS) --dist worksteal
# For the pipeline, which runs the suite in parts side by side (ci.yml): TEST_PART=K/N runs the
# K-th of N parts (tests/pipeline/shard.py), and COV_REPORT= prints no coverage, which is then
# reported once for all parts. By default the whole suite runs and the report follows it.
TEST_PART ?=
COV_REPORT ?= term-missing
YAML_FILES = $(shell find . $(PRUNE) -type f \( -name '*.yml' -o -name '*.yaml' \) -print)
# A literal # cannot be written inside a function call in a way that make 3.81 (macOS) and 4.3
# (Linux) agree on, so it comes from a variable.
HASH := \#
# Shell scripts: every *.sh, plus the `cave` entry point only if it is a shell script.
SHELL_FILES = $(strip $(shell find . $(PRUNE) -type f -name '*.sh' -print) $(shell [ -f ./cave ] && head -n 1 ./cave | grep -qE '^[$(HASH)]!.*sh' && echo ./cave))

.DEFAULT_GOAL := help

.PHONY: help setup lint format typecheck test test-py311 versions scan scan-images check

help: ## List the targets
	@grep -E '^[a-z]+:.*## ' $(MAKEFILE_LIST) | sed -E 's/^([a-z]+):.*## (.*)/  make \1\t\2/'

setup: ## Install Python 3.14 and every dependency from uv.lock
	$(UV) sync --locked

lint: ## Ruff (lint and format check), yamllint, ShellCheck, actionlint, zizmor
	$(RUN) ruff check .
	$(RUN) ruff format --check .
	$(RUN) yamllint --strict $(YAML_FILES)
	@if [ -n "$(SHELL_FILES)" ]; then $(RUN) shellcheck $(SHELL_FILES); else echo "shellcheck: no shell scripts yet"; fi
	@# actionlint-py downloads its binary when it is installed. Locally a missing binary only skips
	@# this step; in the pipeline (CI=true) it is a failure.
	@if $(RUN) actionlint -version >/dev/null 2>&1; then $(RUN) actionlint; \
	elif [ -z "$$CI" ]; then echo "actionlint: binary unavailable, skipped (the pipeline runs it)"; \
	else echo "actionlint: binary unavailable"; exit 1; fi
	@# The workflows, the actions and Dependabot's settings, without the network (.github/zizmor.yml).
	$(RUN) zizmor --offline --quiet .github

format: ## Apply Ruff fixes and formatting
	$(RUN) ruff check --fix .
	$(RUN) ruff format .

typecheck: ## mypy --strict on custom_components, sim, tools and security; ops and cave against Python 3.11
	$(RUN) mypy $(TYPED_DIRS)
	MYPYPATH=ops $(RUN) mypy --python-version 3.11 -p cave_ops
	MYPYPATH=ops $(RUN) mypy --python-version 3.11 cave

test: ## pytest with coverage, in parallel (PYTEST_WORKERS processes, default one per CPU)
	$(RUN) pytest $(XDIST_ARGS) $(if $(TEST_PART),--part=$(TEST_PART)) $(COV_ARGS) --cov-report=$(COV_REPORT)
	@# The floors of coverage hold for the whole suite only: not for a part, and not with
	@# PYTEST_ADDOPTS, which can select tests.
	$(if $(TEST_PART)$(PYTEST_ADDOPTS),@echo "coverage floors: not checked (not the whole suite)",$(RUN) python -m tests.pipeline.floors)

# The tests of the `cave` command must also pass on the oldest Python it supports. They run in an
# isolated environment with only pytest, pytest-xdist to run them in parallel like `make test`, and
# PyYAML for the checks of the YAML files, so that nothing from Home Assistant can creep in. The
# configuration file is not named pytest.ini; see the note in pyproject.toml. uv downloads
# Python 3.11 when it is missing. All three are the versions uv.lock holds, so that a new release
# cannot make this run fail on a commit that passed.
locked = $(shell sed -n '/^name = "$(1)"$$/{n;s/^version = "\(.*\)"$$/\1/p;}' uv.lock)
test-py311: ## The tests of tests/ops on Python 3.11, without Home Assistant
	$(UV) run --isolated --no-project --python 3.11 --with pytest==$(call locked,pytest) --with pytest-xdist==$(call locked,pytest-xdist) \
		--with pyyaml==$(call locked,pyyaml) \
		pytest $(XDIST_ARGS) -c tests/ops/py311.ini --confcutdir=tests/ops tests/ops

versions: ## Home Assistant's version in uv.lock, compose.yaml and ci.yml, and its client libraries, agree
	PYTHONPATH=ops $(RUN) python -m cave_ops.versioncheck

# The security scan's parts that need no Docker (docs/operations.md, "The security scan"). Both ask
# the network, so `check` does not run them: pip-audit over uv.lock with the verdict against
# security/accepted.yaml, and the digest pins of compose.yaml against the registries.
scan: ## pip-audit over uv.lock and the digest pins against the registries (network)
	$(RUN) python -m security.scan dependencies --output $(or $(TMPDIR),/tmp)/cave-pip-audit.json
	$(RUN) python -m security.scan digests

scan-images: ## Grype over the images of compose.yaml and the simulator image (Docker, network)
	$(RUN) python -m security.scan images

check: lint typecheck test test-py311 versions ## Everything that can run locally; hassfest and the stack run only in the pipeline
