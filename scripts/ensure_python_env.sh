#!/usr/bin/env sh
set -eu

# Выбор рабочего интерпретатора Python (локальный .venv или системный Python в Docker)
if [ -x ".venv/bin/python3" ] && .venv/bin/python3 -c "import dotenv, fastapi, uvicorn, httpx, openpyxl" >/dev/null 2>&1; then
  printf '%s\n' ".venv/bin/python3"
  exit 0
fi

if command -v python3 >/dev/null 2>&1 && python3 -c "import dotenv, fastapi, uvicorn, httpx, openpyxl" >/dev/null 2>&1; then
  printf '%s\n' "python3"
  exit 0
fi

# Если .venv отсутствует после сброса контейнера — создаём и ставим зависимости
if ! python3 -m venv --help >/dev/null 2>&1 || ! python3 -m pip --version >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq >&2
    apt-get install -y -qq --no-install-recommends python3-pip python3-venv >&2
  fi
fi

if [ ! -x ".venv/bin/python3" ]; then
  python3 -m venv .venv >&2
fi

.venv/bin/pip install --no-cache-dir -q -r requirements.txt >&2
printf '%s\n' ".venv/bin/python3"
