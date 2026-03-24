VENV_PY := ./.venv/bin/python

.PHONY: install corpus index run bench demo start reset reset-hard docker-up clean

## Set up virtualenv and install the package
install:
	python3 -m venv .venv
	.venv/bin/pip install -U pip setuptools wheel
	.venv/bin/pip install -e .
	@echo ""
	@echo "Done. Activate with: source .venv/bin/activate"

## Generate 10,000 synthetic documents in data/generated/
corpus:
	$(VENV_PY) scripts/generate_corpus.py
	@echo "Corpus ready at data/generated/"

## Build SQLite shard DBs from the corpus
index:
	./scripts/build_index.sh

## Start gateway (:8000) + 3 shard services (:8011-8013)
run:
	./scripts/run_local.sh

## Run latency benchmark against a running gateway (make run first)
bench:
	$(VENV_PY) scripts/benchmark.py

## Full demo: generate corpus (if needed), build index (if needed), start services, seed queries
demo:
	./scripts/demo.sh

## Start services only — assumes index already built (run make index first)
start:
	./scripts/start.sh

## Stop all services
reset:
	./scripts/reset.sh

## Stop all services and wipe var/ and data/generated/
reset-hard:
	./scripts/reset.sh --hard

## Build Docker image and start all services via Docker Compose
docker-up:
	docker compose up --build

## Remove generated index files and corpus
clean:
	rm -rf var/ data/generated/
