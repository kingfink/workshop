#!/usr/bin/env bash
set -euo pipefail

# Keep uv and Python outside HOME, which workshop's sandbox cannot read.
curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh
export UV_PYTHON_INSTALL_DIR=/usr/local/share/uv/python
export UV_CACHE_DIR=.uv-cache

# Install the locked dependencies while the build has network access.
uv sync --locked
