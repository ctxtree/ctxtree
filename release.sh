#!/usr/bin/env bash
# Release the version in package.json: check it, tag it, push the tag. GitHub's publish workflow
# (.github/workflows/publish.yml) then publishes it to PyPI and npm through trusted publishing, so no token is stored
# on this machine. Until trusted publishing is set up on pypi.org and npmjs.com, that workflow fails at its publish
# steps and nothing is published. Run it yourself: bash release.sh
set -euo pipefail
cd "$(dirname "$0")"
v=$(python3 -c "import json; print(json.load(open('package.json'))['version'])")
[ -z "$(git status --porcelain)" ] || { echo "commit first"; exit 1; }
git fetch -q origin
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || { echo "main and origin/main differ: push or pull first"; exit 1; }
python3 -m unittest discover -s tests   # includes: every version number agrees
git tag "v$v"
git push origin "v$v"
echo "== v$v tagged and pushed. It publishes here: https://github.com/ctxtree/ctxtree/actions/workflows/publish.yml"
echo "   PyPI gets it directly. npm stages it: approve it at https://www.npmjs.com/package/ctxtree to publish it."
