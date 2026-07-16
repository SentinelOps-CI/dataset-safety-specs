.PHONY: check extract-diff pytest cargo-test lean-test lint-extracted proof-gate soak perf

check: extract-diff pytest lint-extracted cargo-test lean-test proof-gate

extract-diff:
	lake exe extract_guard
	git diff --exit-code extracted/

pytest:
	pip install -r requirements.txt
	pip install -e .
	python -m pytest python/ extracted/python/tests -m "not slow" \
		--ignore=python/regression_tests.py -v --tb=short

lint-extracted:
	black --check extracted/python/
	flake8 extracted/python/ --max-line-length=88 --extend-ignore=E203,W503
	mypy extracted/python/ds_guard --ignore-missing-imports

cargo-test:
	cd extracted/rust && cargo test

lean-test:
	lake exe test_suite
	lake exe lineage_regression_test

proof-gate:
	python scripts/semantic_proof_gate.py

soak:
	python scripts/soak_scan.py --seconds 30 --batch-size 64 --min-batches-per-sec 20

# Cost / latency harness (optional floors; CI may omit --min-* to avoid flaky hosts)
perf:
	python scripts/measure_perf.py --hash-rows 20000 --scan-batches 200 \
		--min-hash-rows-per-sec 2000 --min-scan-batches-per-sec 20

# Slow proofhash floors (10k/100k); not part of default `make check`
perf-slow:
	python -m pytest extracted/python/tests/test_proofhash_perf.py -m slow -v
