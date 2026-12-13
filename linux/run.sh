#!/bin/sh
# Run CaffeinateBar (Linux) from source without installing.
#   ./run.sh                          tray app
#   ./run.sh --headless --minutes 30  console mode
#   ./run.sh --self-test              verify the inhibitor lock
exec python3 "$(dirname -- "$0")/caffeinate_bar.py" "$@"
