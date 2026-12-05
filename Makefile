.PHONY: run test bench docker-build docker-run

PYTHON ?= python
export PYTHONPATH := src

run:
	$(PYTHON) -m pytest
	$(PYTHON) -m bond_engine.cli --input data/sample_portfolio.json --benchmark 10000

test:
	$(PYTHON) -m pytest

bench:
	$(PYTHON) -m bond_engine.cli --input data/sample_portfolio.json --benchmark 50000

docker-build:
	docker build -t yubi-bond-pricing-engine:latest .

docker-run: docker-build
	docker run --rm yubi-bond-pricing-engine:latest
