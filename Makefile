.DEFAULT_GOAL := start

PORT ?= 3460

.PHONY: start setup test build lint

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
