#!/bin/bash
set -euo pipefail

if [[ $# != 2 || $1 != /* || $2 != /* || -e $1 ]]; then
    echo "Использование: bash desktop/build.sh /полный/путь/новый.app /путь/к/зависимостям" >&2
    exit 2
fi

project="$(cd "$(dirname "$0")/.." && pwd)"
framework="$(python3 -c 'import sys; assert sys.version_info[:2] == (3, 14); print(sys.base_prefix)')"
package="$1"
packages="$2"
[[ -f "$packages/can/__init__.py" && -f "$framework/Python" ]]
contents="$package/Contents"
resources="$contents/Resources"
runtime="$resources/Python"
stdlib="$runtime/lib/python3.14"
engine="$resources/engine"

mkdir -p "$contents/MacOS" "$runtime/bin" "$stdlib/site-packages" "$engine"
cp "$project/desktop/Info.plist" "$contents/"
cp "$project/desktop/bridge.js" "$resources/"
cp "$project/desktop/engine.py" "$engine/"
rsync -a --exclude '__pycache__' "$project/gatewaylab" "$project/ibusbench" "$engine/"
mv "$engine/gatewaylab/web" "$resources/web"
rsync -a --exclude '__pycache__' --exclude '/test' --exclude '/site-packages' \
    --exclude '/config-*' --exclude '/idlelib' --exclude '/tkinter' --exclude '/turtledemo' \
    "$framework/lib/python3.14/" "$stdlib/"
rsync -a --exclude '__pycache__' --exclude '/bin' "$packages/" "$stdlib/site-packages/"

lipo "$framework/Python" -thin arm64 -output "$runtime/Python"
lipo "$framework/Resources/Python.app/Contents/MacOS/Python" -thin arm64 -output "$runtime/bin/python3.14"
install_name_tool -change "$framework/Python" '@executable_path/../Python' "$runtime/bin/python3.14"
codesign --force --sign - "$runtime/Python"
codesign --force --sign - "$runtime/bin/python3.14"

clang++ -std=c++17 -O2 -target arm64-apple-macos13.0 -dynamiclib \
    "$project/native/gateway.cpp" -o "$engine/gatewaylab/libgatewaylab.dylib"
codesign --force --sign - "$engine/gatewaylab/libgatewaylab.dylib"

swiftc -O -target arm64-apple-macos13.0 -module-cache-path "${TMPDIR:-/tmp}/gatewaylab-swift-cache" \
    "$project/desktop/main.swift" -o "$contents/MacOS/GatewayLab"
codesign --force --sign - "$package"
