#!/usr/bin/env bash
# Package the GPU worker code (shared/ + ai/) for Colab: dist/lipsync-worker.zip
# Upload that file to Google Drive at: My Drive/lipsync/lipsync-worker.zip
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
mkdir -p dist
rm -f dist/lipsync-worker.zip
zip -qr dist/lipsync-worker.zip shared ai \
  -x '*/__pycache__/*' '*.pyc' '*/tests/*' '*.egg-info/*' '*/.pytest_cache/*' '*/.DS_Store'
echo "Created dist/lipsync-worker.zip ($(du -h dist/lipsync-worker.zip | cut -f1))"
echo "Upload it to Google Drive as: My Drive/lipsync/lipsync-worker.zip"
