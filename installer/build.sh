#!/bin/sh
# Builds TechMateAI-Setup.exe (needs makensis, pip, unzip). Usage: installer/build.sh OUTPUT_DIR
set -eu
here=$(cd "$(dirname "$0")" && pwd); root=$(dirname "$here"); out=$(cd "$1" && pwd)
work=$(mktemp -d); stage=$work/stage; mkdir -p "$stage/app"
(cd "$root" && git ls-files -co --exclude-standard app start.pyw requirements.txt requirements-gpu.txt version.txt | grep -v '\.pyc$' | tar -cf - -T -) | tar -xf - -C "$stage"
pip download -q uv --platform win_amd64 --only-binary=:all: --no-deps -d "$work/uv"
unzip -q -j "$work"/uv/*.whl '*/scripts/uv.exe' -d "$stage"
version=$(cat "$root/version.txt")
cd "$here"
makensis -V2 -INPUTCHARSET UTF8 -DSTAGE="$stage" -DVERSION="$version" launcher.nsi
makensis -V2 -INPUTCHARSET UTF8 -DSTAGE="$stage" -DOUT="$out/TechMateAI-Setup.exe" setup.nsi
rm -rf "$work"
