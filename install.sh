#!/usr/bin/env bash
set -eu
exec python3 -I -B "$(cd -P -- "$(dirname -- "$0")" && pwd)/install.py" "$@"
