#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
for candidate in python3 python3.13 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    exec "$candidate" "$ROOT/scripts/demo/runtime.py" start "$@"
  fi
done
printf '%s\n' 'Python is missing. Install Python 3.13 and configure the existing virtual environment.' >&2
exit 1
