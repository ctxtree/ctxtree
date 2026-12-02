#!/usr/bin/env bash
# Releases go through the release lane, not this script. The lane runs the preflight in release.json, keeps the
# owner's yes, pushes the version tag (the one thing that starts .github/workflows/publish.yml), then runs the
# after-checks and writes a receipt. No token is stored on any machine: PyPI and npm trust that workflow.
#
#   release-lane request .        the preflight, on main as it stands
#   release-lane approve ID --said "<the owner's words>"
#   release-lane tag ID           PyPI gets it directly; npm stages it for the owner to approve on npmjs.com
#   release-lane after ID
echo "Releases go through the release lane: release-lane request $(cd "$(dirname "$0")" && pwd)"
exit 1
