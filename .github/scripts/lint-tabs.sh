#!/usr/bin/env bash
# Run `songbook-tools lint` in CI and write the result to the job summary.
# Called by .github/workflows/lint-tabs.yaml, after GCP auth and `uv sync`.
#
# Env: TAB (name or Drive id; empty = lint EDITION), EDITION (default current;
# "all" = every tab in the song sheet folders), FOLDER (optional folder to
# search TAB in), GITHUB_STEP_SUMMARY, GITHUB_EVENT_NAME.
#
# On pull requests, and when EDITION is "all", it also surveys how chords are
# spelled across every tab (songbook-tools chord-spellings), to settle
# chord-naming rules.
#
# Exits 0 when lint ran, whether or not it found issues; non-zero when it
# couldn't run (no Drive access, tab not found or ambiguous, a crash).
set -uo pipefail

summary="${GITHUB_STEP_SUMMARY:-/dev/stderr}"
EDITION="${EDITION:-current}"

fail() {
  echo "::error::$1"
  {
    echo "## Lint: couldn't run"
    echo
    echo "$1"
    if [ -n "${2:-}" ]; then
      echo
      echo '```'
      echo "$2"
      echo '```'
    fi
  } >> "$summary"
  exit "${3:-2}"
}

# Lint reads Drive and Docs as the tab-linter service account. Check up front
# that this CI account may impersonate it, and say exactly what to grant if not.
principal=$(uv run --no-sync python -c \
  "from generator.common.config import get_settings; print(get_settings().google_cloud.credentials['tab-linter'].principal)")
if ! gcloud auth print-access-token --impersonate-service-account="$principal" \
  >/dev/null 2>&1; then
  account=$(gcloud auth list --filter=status:ACTIVE --format='value(account)')
  fail "The CI account ${account} can't impersonate ${principal}, which lint reads Drive as. Grant ${account} the \"Service Account Token Creator\" role on ${principal} (Cloud Console → IAM & Admin → Service Accounts → ${principal} → Principals with access → Grant access)."
fi

if [ -n "${TAB:-}" ]; then
  read -ra args <<< "$TAB"
  if [ -n "${FOLDER:-}" ]; then
    args+=(--folder "$FOLDER")
  fi
  target="$TAB"
else
  args=(--edition "$EDITION")
  target="edition $EDITION"
fi

uv run --no-sync songbook-tools lint "${args[@]}" > lint.txt 2> lint.err
code=$?
cat lint.txt
cat lint.err >&2

# 0 is clean and 1 is issues found, but an uncaught exception also exits 1:
# only trust a 1 that ends with lint's own count line.
if [ "$code" -ne 0 ] && ! { [ "$code" -eq 1 ] && tail -n 1 lint.txt | grep -q 'issue(s) found'; }; then
  fail "lint exited with code ${code} for ${target}." "$(tail -n 25 lint.err)" "$(( code > 1 ? code : 2 ))"
fi

{
  echo "## Lint: ${target}"
  echo
  echo '```'
  tail -n 1 lint.txt
  echo '```'
  echo
  echo "### Issues per rule"
  echo
  echo '```'
  grep -oE ' T0[0-9]{2} [a-z-]+' lint.txt | sort | uniq -c | sort -rn || echo "none"
  echo '```'
  echo
  echo "<details><summary>Every issue</summary>"
  echo
  echo '```'
  cat lint.txt
  echo '```'
  echo
  echo "</details>"
} >> "$summary"

# Chord spellings across every tab. A failure here doesn't fail the job: the
# lint above is the job's result.
if [ -z "${TAB:-}" ] && { [ "${GITHUB_EVENT_NAME:-}" = pull_request ] || [ "$EDITION" = all ]; }; then
  if uv run --no-sync songbook-tools chord-spellings --edition all > chords.md 2> chords.err; then
    echo "::group::Chord spellings (all tabs)"
    cat chords.md
    echo "::endgroup::"
    { echo; cat chords.md; } >> "$summary"
  else
    echo "::warning::chord-spellings failed; see the log."
    tail -n 25 chords.err >&2
  fi
fi
