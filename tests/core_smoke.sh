#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
docker run --rm --network none --entrypoint python \
  -v "$PWD/custom_components:/config/custom_components:ro" \
  -v "$PWD/app:/opt/hasscast:ro" -v "$PWD/tests:/tests:ro" \
  -e PYTHONPATH=/opt/hasscast -e PYTHONDONTWRITEBYTECODE=1 \
  ghcr.io/home-assistant/home-assistant:2026.12.3 -u /tests/core_smoke.py
