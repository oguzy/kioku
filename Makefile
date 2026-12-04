# Kioku — common tasks. Run `make` to see them all.

VENV        ?= .venv
PY          := $(VENV)/bin/python
STAMP       := $(VENV)/.installed
ENV_VAL      = $(shell grep -E '^$(1)=' .env 2>/dev/null | head -1 | cut -d= -f2-)
GCP_PROJECT ?= $(call ENV_VAL,GCP_PROJECT)
BOT_NAME    ?= Kioku
CAL_NAME    ?= Family
ROLE        ?= writer
EMAILS      ?=
FORCE       ?=
GCLOUD_DIR  ?= $(HOME)/google-cloud-sdk
GCLOUD_ARCH := $(if $(filter aarch64 arm64,$(shell uname -m)),arm,x86_64)
GCLOUD_URL  := https://dl.google.com/dl/cloudsdk/channels/rapid/downloads/google-cloud-cli-linux-$(GCLOUD_ARCH).tar.gz

COMPOSE_DIR ?= $(HOME)/.docker/cli-plugins
COMPOSE_ARCH := $(shell uname -m | sed -e 's/arm64/aarch64/' -e 's/armv7l/armv7/')
COMPOSE_URL := https://github.com/docker/compose/releases/latest/download/docker-compose-linux-$(COMPOSE_ARCH)

# Run the container as the current user so it can read service-account.json and write ./data
export KIOKU_UID := $(shell id -u)
export KIOKU_GID := $(shell id -g)

# Find a gcloud installed by `make gcloud-install` even before the shell's PATH is reloaded
export PATH := $(GCLOUD_DIR)/bin:$(PATH)

.DEFAULT_GOAL := help
.PHONY: help env install setup gcloud-install google-project calendar-create calendar-share calendar-check \
        telegram-setup telegram-ids telegram-ids-save compose-install up down restart logs test lint format clean

help: ## Show this help
	@awk 'BEGIN {FS = ":.*## "; printf "Usage: make <target>\n\n"} \
	     /^## / {printf "\n\033[1m%s\033[0m\n", substr($$0, 4)} \
	     /^[a-zA-Z_-]+:.*## / {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

## Setup
env: ## Create .env from .env.example (keeps an existing .env)
	@test -f .env && echo "✓ .env exists" || (cp .env.example .env && echo "✓ created .env — fill in the keys")

$(STAMP): pyproject.toml
	python3 -m venv $(VENV)
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -q -e ".[dev]"
	@touch $(STAMP)

install: $(STAMP) ## Create a local virtualenv with Kioku and dev tools

setup: env install google-project calendar-create telegram-setup ## Run all automated setup steps
	@echo
	@echo "Almost done. Each person sends /id to the bot, someone sends /id in the group, then:"
	@echo "  make telegram-ids-save && make up"

## Google Calendar
gcloud-install: ## Install the gcloud CLI into ~/google-cloud-sdk if it is missing (Linux, no sudo)
	@if command -v gcloud >/dev/null 2>&1; then \
		echo "✓ gcloud found: $$(command -v gcloud)"; \
	else \
		echo "→ downloading gcloud CLI into $(GCLOUD_DIR)"; \
		curl -fsSL "$(GCLOUD_URL)" | tar -xz -C "$(dir $(GCLOUD_DIR))" && \
		"$(GCLOUD_DIR)/install.sh" --quiet --usage-reporting false --path-update true && \
		echo "✓ installed gcloud. Open a new terminal to use it outside make."; \
	fi

google-project: env gcloud-install ## Create GCP project, enable Calendar API, make service account key (GCP_PROJECT=...)
	@test -n "$(GCP_PROJECT)" || (echo "✗ Set GCP_PROJECT in .env or run: make google-project GCP_PROJECT=my-kioku-123"; exit 1)
	bash scripts/setup-google.sh "$(GCP_PROJECT)" service-account.json

calendar-create: install ## Create the shared calendar, share it with FAMILY_EMAILS, write its ID to .env
	$(PY) -m kioku.setup calendar-create --name "$(CAL_NAME)" --role $(ROLE) \
		$(if $(EMAILS),--emails "$(EMAILS)") $(if $(FORCE),--force)

calendar-share: install ## Share the calendar with more people (EMAILS=a@gmail.com,b@gmail.com)
	$(PY) -m kioku.setup calendar-share --role $(ROLE) $(if $(EMAILS),--emails "$(EMAILS)")

calendar-check: install ## Check the bot can access the calendar and list who it's shared with
	$(PY) -m kioku.setup calendar-check

## Telegram
telegram-setup: install ## Set the bot's commands, description and display name (BOT_NAME=Kioku)
	$(PY) -m kioku.setup telegram-setup --name "$(BOT_NAME)"

telegram-ids: install ## Show user and group IDs that recently messaged the bot
	$(PY) -m kioku.setup telegram-ids

telegram-ids-save: install ## Write those IDs to ALLOWED_USER_IDS and NOTIFY_CHAT_ID in .env
	$(PY) -m kioku.setup telegram-ids --write

## Run (Docker)
compose-install: ## Install the Docker Compose plugin into ~/.docker/cli-plugins if it is missing (no sudo)
	@command -v docker >/dev/null 2>&1 || (echo "✗ docker not found. Install Docker first: https://docs.docker.com/engine/install/"; exit 1)
	@if docker compose version >/dev/null 2>&1; then \
		echo "✓ $$(docker compose version)"; \
	else \
		echo "→ downloading Docker Compose into $(COMPOSE_DIR)"; \
		mkdir -p "$(COMPOSE_DIR)" && \
		curl -fsSL "$(COMPOSE_URL)" -o "$(COMPOSE_DIR)/docker-compose" && \
		chmod +x "$(COMPOSE_DIR)/docker-compose" && \
		echo "✓ installed: $$(docker compose version)"; \
	fi

up: compose-install ## Build and start the bot in the background
	@mkdir -p data
	docker compose up -d --build

down: ## Stop the bot
	docker compose down

restart: ## Restart after changing .env
	docker compose up -d --force-recreate

logs: ## Follow the bot's logs
	docker compose logs -f

## Development
test: install ## Run the tests
	$(PY) -m pytest -q

lint: install ## Lint and check formatting
	$(VENV)/bin/ruff check . && $(VENV)/bin/ruff format --check .

format: install ## Auto-format the code
	$(VENV)/bin/ruff format . && $(VENV)/bin/ruff check --fix .

clean: ## Remove the virtualenv and caches
	rm -rf $(VENV) .pytest_cache .ruff_cache *.egg-info
