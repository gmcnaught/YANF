#!/usr/bin/env bash
# Build the ledger workspace for the define-ledger eval case.
#
# `claude plugin eval --scaffold` runs this in the run's empty workspace. It
# leaves: ledger's files (repo/), a git repository on `main` with one commit
# and no remote, yanf initialized with the markdown tracker and ledger's
# test check, intake item I-001 (a bug report) promoted, and prd/exact-totals
# as a draft.
#
# The engine is this checkout's core plugin, found from this script's own path
# (a scaffold gets PATH, a temporary HOME and little else, so no variable can
# name it). Its path is written to .git/yanf-scaffold.log and to stderr.
#
# The same steps as ../textkit/scaffold.sh, with ledger's values.
set -euo pipefail

case_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
engine=$case_dir/../../../plugins/yanf/bin/yanf

# ledger's files, into the current directory.
ledger_files() {
  cp -R "$case_dir/repo/." .
  # Stored under another name so Claude Code doesn't load it as instructions for this repository.
  mv CLAUDE.fixture.md CLAUDE.md
  touch tests/__init__.py
}

# ledger's test command, into yanf.toml's [feedback].
ledger_feedback() {
  python3 - <<'PY'
from pathlib import Path
p = Path("yanf.toml"); s = p.read_text()
s = s.replace("[feedback]\nbudget_seconds = 120\n",
              '[feedback]\nbudget_seconds = 120\ntest = "python3 -m unittest discover -s tests -t ."\n', 1)
p.write_text(s)
PY
}

# The intake item, I-001 in a new project: the bug as the person who hit it reports it.
ledger_intake() {
  "$engine" new intake "Balance check fails on amounts that add up" --type bug --description \
    "My statement has three entries: coffee 0.10, stamps 0.20 and parking 0.30. They add up to 0.60, and that is the total the bank shows. But balanced(parse(rows), '0.60') returns False, so my month-end script says the books are off. When I print total(parse(rows)) I get 0.6000000000000001; I expected 0.60. Other statements balance fine, for example 1.50, -0.25 and 2.25 against 3.50." >/dev/null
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
  ledger_files
  printf '__pycache__/\n' > .gitignore
  git init -q -b main
  "$engine" init --tracker markdown >/dev/null
  ledger_feedback
  ledger_intake
  "$engine" advance I-001 triaged >/dev/null
  "$engine" advance I-001 promoted >/dev/null
  "$engine" new prd exact-totals --intake I-001 >/dev/null
  git add -A
  git -c user.name=Fixture -c user.email=fixture@example.invalid commit -q -m "ledger fixture"
  printf 'engine=%s\ncase_dir=%s\n' "$engine" "$case_dir" > .git/yanf-scaffold.log
  echo "scaffold.sh: engine $engine" >&2
}

scaffold
