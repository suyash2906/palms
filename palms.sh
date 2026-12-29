#!/bin/sh
# Starts PALMS. The first time this sets it up, all inside this folder: only that uses the internet.
# To end PALMS, close its window, press Ctrl+C in it, or use its icon by the clock.
set -eu
cd "$(dirname "$(readlink -f "$0")")"
if ! cmp -s uv.lock .tools/ready || ! .venv/bin/python -c '' 2> /dev/null; then
    sh setup/unix.sh
fi
printf '\033]0;PALMS\007'                                 # what this window is called
exec .venv/bin/python -m palms "$@"
