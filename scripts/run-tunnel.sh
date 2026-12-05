#!/bin/sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
python="$root/.venv/bin/python"
exec "$python" -I -m wechat_dot_bridge.tunnel "$@"
