#!/usr/bin/env bash
# Impeccable's design checker (no model) on every page of a site, at a desktop and a phone width.
#
#   tools/design-check.sh <base-url> [path ...]
#
# With no paths, the pages come from the site's sitemap (sitemap-0.xml, as Astro writes it, else sitemap.xml), else "/".
# The base can be a local build (http://127.0.0.1:4403) or the live domain (https://example.com).
# This header names no machine, path or repo: the script is copied into public site repos.
# Each scan's JSON goes to $OUT (default: a temp folder); the path is printed at the end.
# A page that shows findings is scanned again: they count when a second scan shows findings too, and a third
# scan decides when the first two disagree. One load without its stylesheet reads as a page full of faults
# (2026-12-18: a live page showed 33 findings on one scan and none on the next).
# Exit: 0 nothing above an advisory, 1 a finding above an advisory, 3 a page could not be scanned.
set -uo pipefail

base="${1:?usage: tools/design-check.sh <base-url> [path ...]}"
base="${base%/}"
shift
here="$(cd "$(dirname "$0")/.." && pwd)"
# The skill's launcher when the repo holds the skill, else the same checker from npm (a site repo's CI).
if [ -n "${IMPECCABLE:-}" ]; then
  read -r -a detector <<<"$IMPECCABLE"
elif [ -x "$here/.claude/skills/impeccable/scripts/impeccable" ]; then
  detector=("$here/.claude/skills/impeccable/scripts/impeccable")
else
  detector=(npx -y impeccable@4.13.2)
fi
out="${OUT:-$(mktemp -d)}"
mkdir -p "$out"

# The detector's own Chrome can't start with its sandbox on some machines: use Playwright's newest Chromium without it.
if [ -z "${CHROME_PATH:-}" ]; then
  chrome="$(ls -d "$HOME"/.cache/ms-playwright/chromium-*/chrome-linux64/chrome 2>/dev/null | sort -V | tail -1)"
  [ -n "$chrome" ] || chrome="$(command -v google-chrome || command -v chromium || command -v chromium-browser || true)"
  [ -n "$chrome" ] || { echo "no Chrome: none in ~/.cache/ms-playwright and none on PATH" >&2; exit 3; }
  wrapper="$out/chrome-nosandbox.sh"
  printf '#!/bin/sh\nexec "%s" --no-sandbox "$@"\n' "$chrome" > "$wrapper"
  chmod +x "$wrapper"
  export CHROME_PATH="$wrapper"
fi

# MAX_PAGES caps a long sitemap; the first pages in it are kept.
if [ "$#" -gt 0 ]; then
  paths=("$@")
else
  for map in sitemap-0.xml sitemap.xml; do
    mapfile -t paths < <(curl -fsS "$base/$map" 2>/dev/null | grep -o '<loc>[^<]*' | sed -E 's#<loc>https?://[^/]+##')
    [ "${#paths[@]}" -gt 0 ] && break
  done
  [ "${#paths[@]}" -gt 0 ] || paths=("/")
  [ -n "${MAX_PAGES:-}" ] && paths=("${paths[@]:0:$MAX_PAGES}")
fi

# One line for one scan's JSON: "FINDINGS ..." when it holds anything above an advisory, else "ok ...".
summarise() {
  python3 -I - "$@" <<'EOF'
import json, sys
f, path, vp = sys.argv[1:]
d = json.load(open(f))
items = d if isinstance(d, list) else d.get("findings", [])
hard = [x for x in items if x.get("severity") != "advisory"]
names = sorted({x.get("antipattern") or x.get("rule") or x.get("id") or "?" for x in items})
print(("FINDINGS" if hard else "ok") + f"  {path}  {vp}  {len(hard)} above advisory, {len(items) - len(hard)} advisory  {' '.join(names)}")
EOF
}

status=0
for vp in 1440x900 390x844; do
  for path in "${paths[@]}"; do
    name="$(printf '%s' "${path:-/}" | tr '/' '_')"
    file="$out/${name}-${vp}.json"
    with=0
    clean=0
    line=""
    rc=0
    for try in 1 2 3; do
      timeout 180 "${detector[@]}" detect --json "$base$path" --viewport "$vp" > "$file" 2> "$file.err"
      rc=$?
      if [ "$rc" -ne 0 ] && [ "$rc" -ne 2 ]; then break; fi
      rc=0
      line="$(summarise "$file" "$path" "$vp")"
      case "$line" in
        FINDINGS*) with=$((with + 1)); cp "$file" "$file.scan$try" ;;
        *) clean=$((clean + 1)) ;;
      esac
      # Done: clean the first time, findings twice, or clean twice. The last scan is always the verdict.
      if [ "$with" -eq 0 ] || [ "$with" -ge 2 ] || [ "$clean" -ge 2 ]; then break; fi
    done
    if [ "$rc" -ne 0 ]; then
      echo "COULD NOT SCAN  $path  $vp  (exit $rc, see $file.err)"
      status=3
      continue
    fi
    if [ "$with" -gt 0 ] && [ "$clean" -gt 0 ]; then
      line="$line  ($with of $((with + clean)) scans showed findings; those scans are kept as $file.scanN)"
    fi
    echo "$line"
    case "$line" in FINDINGS*) [ "$status" -eq 0 ] && status=1 ;; esac
  done
done
echo "JSON for each scan: $out"
exit "$status"
