#!/bin/bash

PROJECT_DIR="/home/smt06/seoul-air-etl"
PYTHON_PATH="$PROJECT_DIR/.venv/bin/python"

echo "===== CSV 초기 적재 시작: $(date '+%Y-%m-%d %H:%M:%S') ====="

cd "$PROJECT_DIR" || exit 1

"$PYTHON_PATH" "$PROJECT_DIR/src/initial_load.py"

echo "===== CSV 초기 적재 종료: $(date '+%Y-%m-%d %H:%M:%S') ====="
echo ""
