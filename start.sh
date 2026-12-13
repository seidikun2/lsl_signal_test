#!/bin/sh
# Allow paths with spaces and invocation from another working directory.
set -eu
cd "$(dirname "$0")"
python=.venv-bench/bin/python
if [ ! -x "$python" ]; then
    # A pyenv shim may exist even when it cannot resolve the current version.
    if python3.12 -c 'import venv' >/dev/null 2>&1; then
        python3.12 -m venv .venv-bench
    elif command -v pyenv >/dev/null 2>&1 && version=$(pyenv latest 3.12 2>/dev/null); then
        echo "Using Python $version from pyenv for LSL Bench."
        PYENV_VERSION="$version" pyenv exec python -m venv .venv-bench
    else
        echo 'Python 3.12 with venv is required. If using pyenv, select an installed 3.12 version with pyenv local in the project directory.' >&2
        exit 1
    fi
fi
"$python" -m pip install --disable-pip-version-check --quiet --only-binary=:all: -r requirements.txt
exec "$python" main.py "$@"
