#!/usr/bin/env bash
# Build a small project for end-to-end runs of the YANF plugins with Claude Code.
#
#   tests/e2e/make_fixture.sh DIR [--tracker github]
#
# DIR gets: a tiny Python package with tests, yanf initialized with a test
# check, a local bare repository (DIR.origin.git) as `origin`, a `gh` double on
# bin/ that records every call in .gh-calls.log instead of calling GitHub, and
# an intake idea.
#
# The default tracker is markdown, and origin is the bare repository's path.
# With --tracker github, yanf.toml says tracker = "github", and origin is
# github.invalid:example/textkit.git, a GitHub-shaped remote that an ssh
# double (bin/ssh-origin, set as core.sshCommand) serves from the same bare
# repository, so the tracker can read an owner and repository from it and
# `yanf forge` can push to it. Nothing reaches the network.
set -euo pipefail
usage="usage: make_fixture.sh DIR [--tracker markdown|github]"
dir=${1:?$usage}
shift
tracker=markdown
while [ $# -gt 0 ]; do
  case $1 in
    --tracker) tracker=${2:?$usage}; shift 2 ;;
    --tracker=*) tracker=${1#--tracker=}; shift ;;
    *) echo "$usage" >&2; exit 2 ;;
  esac
done
case $tracker in
  markdown|github) ;;
  *) echo "make_fixture.sh: tracker '$tracker' isn't supported here (markdown or github)" >&2; exit 2 ;;
esac
here=$(cd "$(dirname "$0")" && pwd)
yanf="$here/../../plugins/yanf/bin/yanf"

mkdir -p "$dir" && cd "$dir"
dir=$(pwd)
mkdir -p textkit tests bin
cat > textkit/__init__.py <<'PY'
"""Small text helpers."""


def words(text):
    """Split text into words on whitespace."""
    return text.split()
PY
touch tests/__init__.py
cat > tests/test_words.py <<'PY'
import unittest

from textkit import words


class WordsTest(unittest.TestCase):
    def test_splits_on_whitespace(self):
        self.assertEqual(words(" a  b\tc "), ["a", "b", "c"])
PY
cat > CLAUDE.md <<'MD'
# textkit
Run tests with `python3 -m unittest discover -s tests -t .`.
MD
cp "$here/gh_double.py" bin/gh
chmod +x bin/gh
origin="$dir.origin.git"
if [ "$tracker" = github ]; then
  cat > bin/ssh-origin <<SH
#!/bin/sh
# ssh double for origin (github.invalid:example/textkit.git): runs git's own
# upload-pack or receive-pack on the local bare repository. Git calls it as
# \`ssh-origin HOST "git-upload-pack 'PATH'"\` (ssh.variant = simple).
case "\$2" in
  git-upload-pack\ *) exec git upload-pack "$origin" ;;
  git-receive-pack\ *) exec git receive-pack "$origin" ;;
  git-upload-archive\ *) exec git upload-archive "$origin" ;;
esac
echo "ssh-origin: unsupported command: \$2" >&2
exit 1
SH
  chmod +x bin/ssh-origin
fi
printf '.gh-calls.log\n.gh-state.json\n__pycache__/\n' > .gitignore

git init -q -b main
"$yanf" init --tracker "$tracker" >/dev/null
python3 - <<'PY'
from pathlib import Path
p = Path("yanf.toml"); s = p.read_text()
s = s.replace("[feedback]\nbudget_seconds = 120\n",
              '[feedback]\nbudget_seconds = 120\ntest = "python3 -m unittest discover -s tests -t ."\n', 1)
p.write_text(s)
PY
"$yanf" new intake "Make URL slugs from titles" --description \
  "Blog authors want a slugify(text) helper: lowercase, ASCII only, words joined by hyphens, no leading or trailing hyphens. Titles can be empty or all punctuation." >/dev/null
git add -A
git -c user.name=Fixture -c user.email=fixture@example.invalid commit -q -m "textkit fixture"
git init -q --bare "$origin"
if [ "$tracker" = github ]; then
  git config core.sshCommand "$dir/bin/ssh-origin"
  git config ssh.variant simple
  git remote add origin github.invalid:example/textkit.git
else
  git remote add origin "$origin"
fi
git -c push.negotiate=false push -q -u origin main 2>/dev/null
echo "$dir"
