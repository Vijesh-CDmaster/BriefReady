#!/usr/bin/env bash
# Milestone 1 verification: schema drift, live schema, and test suite.
set -o pipefail
cd "$(dirname "$0")/.."

./.venv/Scripts/python.exe -m alembic check > /tmp/alembic_check.log 2>&1
check_status=$?
echo "ALEMBIC_CHECK_EXIT=$check_status"
grep -E "Detected|FAILED|No new" /tmp/alembic_check.log || true

./.venv/Scripts/python.exe -m scripts.verify_schema > /tmp/verify.log 2>&1
verify_status=$?
echo "VERIFY_SCHEMA_EXIT=$verify_status"
tail -6 /tmp/verify.log

./.venv/Scripts/python.exe -m pytest -q > /tmp/pytest.log 2>&1
pytest_status=$?
echo "PYTEST_EXIT=$pytest_status"
tail -2 /tmp/pytest.log
