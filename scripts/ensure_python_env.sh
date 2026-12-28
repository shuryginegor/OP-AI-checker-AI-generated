#!/usr/bin/env sh
set -eu

# Выбор рабочего интерпретатора Python (локальный .venv или системный Python в Docker)
if [ -x ".venv/bin/python3" ] && .venv/bin/python3 -c "import dotenv, fastapi, uvicorn, httpx, openpyxl, multipart" >/dev/null 2>&1; then
  printf '%s\n' ".venv/bin/python3"
  exit 0
fi

if command -v python3 >/dev/null 2>&1 && python3 -c "import dotenv, fastapi, uvicorn, httpx, openpyxl, multipart" >/dev/null 2>&1; then
  printf '%s\n' "python3"
  exit 0
fi

# Если .venv отсутствует после сброса контейнера — создаём и ставим зависимости
if [ "$(id -u)" -eq 0 ] && { ! python3 -m venv --help >/dev/null 2>&1 || ! python3 -m pip --version >/dev/null 2>&1; }; then
  if command -v apt-get >/dev/null 2>&1; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq >&2 || true
    apt-get install -y -qq --no-install-recommends python3-pip python3-venv >&2 || true
  fi
fi

if [ ! -x ".venv/bin/python3" ]; then
  if python3 -m ensurepip --version >/dev/null 2>&1; then
    python3 -m venv .venv >&2
  else
    python3 -m venv --without-pip .venv >&2
  fi
fi

if ! .venv/bin/python3 -m pip --version >/dev/null 2>&1; then
  tmp_get_pip="$(mktemp /tmp/get-pip.XXXXXX.py)"
  trap 'rm -f "$tmp_get_pip"' EXIT INT TERM
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "https://bootstrap.pypa.io/get-pip.py" -o "$tmp_get_pip" >&2
  elif command -v wget >/dev/null 2>&1; then
    wget -qO "$tmp_get_pip" "https://bootstrap.pypa.io/get-pip.py" >&2
  else
    python3 -c "import urllib.request; urllib.request.urlretrieve('https://bootstrap.pypa.io/get-pip.py', '$tmp_get_pip')" >&2
  fi
  .venv/bin/python3 "$tmp_get_pip" --no-warn-script-location >&2
  rm -f "$tmp_get_pip"
  trap - EXIT INT TERM
fi

.venv/bin/python3 -m pip install --no-cache-dir -q -r requirements.txt >&2
printf '%s\n' ".venv/bin/python3"
