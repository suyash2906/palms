#!/bin/sh
# Fetches PALMS into the folder PALMS in your home folder, and starts it:
#
#     curl -fsSL https://raw.githubusercontent.com/suyash2906/palms/main/setup/install.sh | sh
#
# The same line brings a PALMS that is there already up to date. Its settings stay as they are.
set -eu

main() {
    folder=${PALMS_FOLDER:-$HOME/PALMS}
    source=${PALMS_SOURCE:-https://github.com/suyash2906/palms/archive/refs/heads/main.tar.gz}
    if [ -d "$folder" ] && [ ! -f "$folder/palms.sh" ] && [ -n "$(ls -A "$folder")" ]; then
        echo "There is a folder $folder already, with something else in it." >&2
        echo "Set PALMS_FOLDER to another place, or move that folder, and try again." >&2
        exit 1
    fi
    new=$(mktemp -d)
    trap 'rm -rf "$new"' EXIT
    echo "Fetching PALMS into $folder"
    if command -v curl > /dev/null; then
        curl -fsSL --retry 3 "$source" | tar -xz -C "$new" --strip-components 1
    else
        wget -qO- "$source" | tar -xz -C "$new" --strip-components 1
    fi
    [ -f "$new/palms.sh" ] || { echo 'That did not work. Is this computer online?' >&2; exit 1; }
    mkdir -p "$folder"
    [ ! -f "$folder/config.toml" ] || cp "$folder/config.toml" "$new/config.toml"
    rm -rf "$folder/palms" "$folder/tests" "$folder/setup"
    cp -R "$new/." "$folder/"
    rm -rf "$new"
    trap - EXIT
    if [ -r /dev/tty ] && (: < /dev/tty) 2> /dev/null; then
        exec "$folder/palms.sh" < /dev/tty                # what comes down the pipe is this file
    fi
    exec "$folder/palms.sh"
}

main                                                      # only once all of it has arrived
