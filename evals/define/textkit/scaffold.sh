#!/usr/bin/env bash
# Build the textkit workspace for the define-textkit eval case.
#
# `claude plugin eval --scaffold` runs this in the run's empty workspace. It
# leaves: textkit's files (repo/), a git repository on `main` with one commit
# and no remote, yanf initialized with the markdown tracker and textkit's
# test check, intake item I-001 promoted, and prd/slugify as a draft.
#
# The engine is this checkout's core plugin, found from this script's own path
# (a scaffold gets PATH, a temporary HOME and little else, so no variable can
# name it). Its path is written to .git/yanf-scaffold.log and to stderr.
#
# tests/e2e/make_fixture.sh sources this file with `--lib` to reuse textkit's
# files, check and intake text without running the steps below.
set -euo pipefail

case_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
engine=$case_dir/../../../plugins/yanf/bin/yanf

# textkit's files, into the current directory.
textkit_files() {
  cp -R "$case_dir/repo/." .
  # Stored under another name so Claude Code doesn't load it as instructions for this repository.
  mv CLAUDE.fixture.md CLAUDE.md
  touch tests/__init__.py
}

# textkit's test command, into yanf.toml's [feedback].
textkit_feedback() {
  python3 - <<'PY'
from pathlib import Path
p = Path("yanf.toml"); s = p.read_text()
s = s.replace("[feedback]\nbudget_seconds = 120\n",
              '[feedback]\nbudget_seconds = 120\ntest = "python3 -m unittest discover -s tests -t ."\n', 1)
p.write_text(s)
PY
}

# The intake item, I-001 in a new project.
textkit_intake() {
  "$engine" new intake "Make URL slugs from titles" --description \
    "Blog authors want a slugify(text) helper: lowercase, ASCII only, words joined by hyphens, no leading or trailing hyphens. Titles can be empty or all punctuation." >/dev/null
}

scaffold() {
  if [ ! -d "$case_dir/repo" ]; then
    echo "scaffold.sh: no repo/ beside the script (looked in $case_dir)" >&2
    exit 1
  fi
  if [ ! -x "$engine" ]; then
    echo "scaffold.sh: the engine isn't an executable file: $engine" >&2
    exit 1
  fi
  export YANF_ACTOR=Fixture
  textkit_files
  printf '__pycache__/\n' > .gitignore
  git init -q -b main
  "$engine" init --tracker markdown >/dev/null
  textkit_feedback
  textkit_intake
  "$engine" advance I-001 triaged >/dev/null
  "$engine" advance I-001 promoted >/dev/null
  "$engine" new prd slugify --intake I-001 >/dev/null
  git add -A
  git -c user.name=Fixture -c user.email=fixture@example.invalid commit -q -m "textkit fixture"
  printf 'engine=%s\ncase_dir=%s\n' "$engine" "$case_dir" > .git/yanf-scaffold.log
  echo "scaffold.sh: engine $engine" >&2
}

if [ "${1:-}" != --lib ]; then
  scaffold
fi
