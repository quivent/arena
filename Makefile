.DEFAULT_GOAL := start

PORT ?= 3460

.PHONY: start setup test build lint local local-setup runner runner-status runner-stop

node_modules/.package-lock.json: package.json package-lock.json
	npm ci

setup: node_modules/.package-lock.json

start: setup
	ARENA_PORT=$(PORT) ./arena

test: setup
	python3 -m unittest discover -s tests -v

build: setup
	npm run build

lint: setup
	npm run lint

.arena-local-gemma/bin/optiq: local/requirements-gemma.txt
	python3 -m venv .arena-local-gemma
	.arena-local-gemma/bin/python -m pip install --upgrade pip
	.arena-local-gemma/bin/python -m pip install -r local/requirements-gemma.txt

.arena-local-qwen/bin/mlx_vlm.server: local/requirements-qwen.txt
	python3 -m venv .arena-local-qwen
	.arena-local-qwen/bin/python -m pip install --upgrade pip
	.arena-local-qwen/bin/python -m pip install -r local/requirements-qwen.txt

local-setup: setup .arena-local-gemma/bin/optiq .arena-local-qwen/bin/mlx_vlm.server

local: local-setup
	python3 local/launch.py

runner: local-setup
	./arena runner start

runner-status:
	./arena runner status

runner-stop:
	./arena runner stop
