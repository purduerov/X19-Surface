#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
MEDIAMTX_DIR="$REPO_ROOT/src/zmq/python/videos"
MEDIAMTX_BIN="$MEDIAMTX_DIR/mediamtx"

mkdir -p "$MEDIAMTX_DIR"

if [ -f "$MEDIAMTX_BIN" ]; then
    echo "MediaMTX executable found at $MEDIAMTX_BIN"
    chmod +x "$MEDIAMTX_BIN"
    exit 0
fi

if ! command -v curl >/dev/null 2>&1; then
    echo "curl is required to download MediaMTX" >&2
    exit 1
fi

arch="$(uname -m)"
case "$arch" in
    x86_64)
        asset_arch="amd64"
        ;;
    aarch64|arm64)
        asset_arch="arm64v8"
        ;;
    *)
        echo "Unsupported architecture: $arch" >&2
        exit 1
        ;;
esac

release_json="$(curl -fsSL https://api.github.com/repos/bluenviron/mediamtx/releases/latest)"
asset_url="$(python3 -c 'import json, sys
release = json.load(sys.stdin)
asset_arch = sys.argv[1]
for asset in release.get("assets", []):
    name = asset.get("name", "")
    if name.endswith("linux_" + asset_arch + ".tar.gz"):
        print(asset["browser_download_url"])
        break
' "$asset_arch" <<< "$release_json")"

if [ -z "$asset_url" ]; then
    echo "Could not find a MediaMTX Linux $asset_arch release asset" >&2
    exit 1
fi

archive="$(mktemp)"
extract_dir="$(mktemp -d)"
trap 'rm -f "$archive"; rm -rf "$extract_dir"' EXIT

echo "Downloading MediaMTX from $asset_url"
curl -fL "$asset_url" -o "$archive"
tar -xzf "$archive" -C "$extract_dir"

if [ ! -f "$extract_dir/mediamtx" ]; then
    echo "Downloaded archive did not contain the mediamtx executable" >&2
    exit 1
fi

install -m 0755 "$extract_dir/mediamtx" "$MEDIAMTX_BIN"
echo "MediaMTX downloaded successfully to $MEDIAMTX_BIN"
