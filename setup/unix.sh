#!/bin/sh
# Sets PALMS up, all inside its own folder: Python, the packages and the tracking models. This is
# the only time that PALMS uses the internet. palms.sh runs this when it is needed.
set -eu
cd "$(dirname "$0")/.."

fail() {
    printf '\n  PALMS could not set itself up: %s\n' "$1" >&2
    exit 1
}

# uv fetches Python and the packages, exactly those that uv.lock names.
version=0.14.0
machine=$(uname -m)
# A terminal can pretend that a newer Mac is an older one.
[ "$(sysctl -n hw.optional.arm64 2> /dev/null || true)" = 1 ] && machine=arm64
case "$(uname -s) $machine" in
    'Darwin arm64')
        what=aarch64-apple-darwin
        sum=9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1 ;;
    'Darwin x86_64')
        what=x86_64-apple-darwin
        sum=07fdb9ee2c47f75a690aa112499a47795d16f4d4c6003e1fb039d129a7f75f45 ;;
    'Linux x86_64')
        what=x86_64-unknown-linux-musl
        sum=faea6f7a44be208b108a0356a889cad02491e558920276c8622cf8c9d2caca08 ;;
    *) fail "its hand tracking does not exist for a computer like this ($(uname -s) $machine)." ;;
esac
if [ "$(uname -s)" = Darwin ]; then
    [ "$(sw_vers -productVersion | cut -d. -f1)" -ge 14 ] || fail 'it needs macOS 14 or a newer one.'
else
    # What the packages are built for. Ubuntu has it since 22.04, Debian since 12, Fedora since 35.
    glibc=$(getconf GNU_LIBC_VERSION 2> /dev/null | sed 's/.* 2\.//' || true)
    [ "${glibc:-0}" -ge 34 ] 2> /dev/null || fail 'this Linux is too old for it, or of another kind.'
fi

fetch() {
    if command -v curl > /dev/null; then
        curl -fsSL --retry 3 -o "$2" "$1"
    elif command -v wget > /dev/null; then
        wget -qO "$2" "$1"
    else
        fail 'it needs curl or wget to fetch something. Install one of them.'
    fi
}

free=$(df -Pk . | awk 'NR == 2 { print $4 }')
[ "${free:-9999999}" -ge 2000000 ] || fail 'there are less than 2 GB free here. It needs that for a moment.'

printf '\n  PALMS sets itself up. That takes a few minutes, once: some 300 MB are fetched.\n'
printf '  Everything goes into %s\n\n' "$PWD"
mkdir -p .tools
rm -f .tools/ready

uv=.tools/uv-$version/uv
if [ ! -x "$uv" ]; then
    fetch "https://github.com/astral-sh/uv/releases/download/$version/uv-$what.tar.gz" .tools/uv.tgz ||
        fail 'there is no way to github.com. Is this computer connected to the internet?'
    found=$( (sha256sum .tools/uv.tgz 2> /dev/null || shasum -a 256 .tools/uv.tgz) | cut -d' ' -f1)
    if [ "$found" != "$sum" ]; then
        rm .tools/uv.tgz
        fail 'what was fetched is not what it should be, so it is not used. Try again.'
    fi
    mkdir -p ".tools/uv-$version"
    tar -xzf .tools/uv.tgz -C ".tools/uv-$version" --strip-components 1
    rm .tools/uv.tgz
fi
UV_PYTHON_INSTALL_DIR=$PWD/.tools/python UV_CACHE_DIR=$PWD/.tools/cache \
    UV_PROJECT_ENVIRONMENT=$PWD/.venv UV_NO_CONFIG=1 UV_MANAGED_PYTHON=1 UV_PYTHON_INSTALL_BIN=0 \
    "$uv" sync --frozen || fail 'the packages could not be fetched. Start PALMS again to go on.'
.venv/bin/python -m palms setup || fail 'the tracking models could not be fetched. Start it again.'
rm -rf .tools/cache
cp uv.lock .tools/ready                                   # palms.sh compares the two
