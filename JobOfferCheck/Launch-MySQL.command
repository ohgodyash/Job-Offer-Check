#!/bin/zsh
set -eu
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1
for runtime in .venv/bin/python /opt/anaconda3/bin/python python3; do
  if "$runtime" -c 'import sys, fastapi, sqlalchemy, sklearn, multipart, uvicorn, tldextract, httpx, scipy, PIL; assert sys.version_info >= (3,11)' 2>/dev/null; then
    exec "$runtime" mysql_local.py launch.py "$@"
  fi
done
echo "Python dependencies are missing. See README.md for setup."
exit 1
