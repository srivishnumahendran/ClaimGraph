#!/bin/sh
# Download the pinned embedding model and verify its checksums.
set -eu
dest="${1:-models/bge-small-en-v1.5}"
rev=5c38ec7c405ec4b44b94cc5a9bb96e735b38267a
base="https://huggingface.co/BAAI/bge-small-en-v1.5/resolve/$rev"
mkdir -p "$dest"
get() {
  [ -f "$dest/$2" ] || { curl -fsSL --retry 3 --max-time 900 -o "$dest/$2.part" "$base/$1" && mv "$dest/$2.part" "$dest/$2"; }
}
get onnx/model.onnx model.onnx
get tokenizer.json tokenizer.json
cd "$dest"
sum() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }
check() { [ "$(sum "$1")" = "$2" ] || { echo "checksum mismatch: $1" >&2; rm -f "$1"; exit 1; }; }
check model.onnx 828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35
check tokenizer.json d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66
echo "embedding model ready in $dest"
