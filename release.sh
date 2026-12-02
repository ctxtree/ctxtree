#!/usr/bin/env bash
# Publish the version in package.json to npm and PyPI. Run it in your own terminal: bash release.sh
# It stops for the logins. PyPI: username __token__, password a token scoped to the ctxtree project
# (https://pypi.org/manage/project/ctxtree/settings/ , "Create a token for ctxtree").
set -euo pipefail
cd "$(dirname "$0")"
v=$(python3 -c "import json; print(json.load(open('package.json'))['version'])")
[ -z "$(git status --porcelain)" ] || { echo "commit first"; exit 1; }
python3 -m unittest discover -s tests   # includes: every version number agrees

python3 -m venv /tmp/ctxtree-release && /tmp/ctxtree-release/bin/pip install -q build twine
rm -rf dist && /tmp/ctxtree-release/bin/python -m build && rm -rf build ./*.egg-info
/tmp/ctxtree-release/bin/twine check dist/*

echo "== npm: ctxtree $v (it asks you to log in if you are not)"
npm whoami >/dev/null 2>&1 || npm login
npm publish

echo "== PyPI: ctxtree $v"
/tmp/ctxtree-release/bin/twine upload dist/*

git tag "v$v" && git push origin "v$v"
echo "== Done: ctxtree $v. Tell Claude, and it will check both live."
