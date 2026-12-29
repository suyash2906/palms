#!/bin/sh
# Runs a command in a window of Terminal, as somebody at the Mac would, and shows what it said.
# Whatever GitHub starts itself counts as work in the background there. That gets its timers up to
# four times too late, and most of the tests need them in time.
set -eu
job=$(mktemp -d)/job.command
{
    echo '#!/bin/sh'
    echo "cd '$PWD'"
    echo "$* > '$job.txt' 2>&1"
    echo "echo \$? > '$job.done'"
} > "$job"
chmod +x "$job"
open -a Terminal "$job"
while [ ! -s "$job.done" ]; do sleep 1; done
cat "$job.txt"
exit "$(cat "$job.done")"
