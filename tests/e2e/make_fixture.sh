#!/usr/bin/env bash
# Build a small project for end-to-end runs of the YANF plugins with Claude Code.
#
#   tests/e2e/make_fixture.sh DIR
#
# DIR gets: a tiny Python package with tests, yanf initialized with a test
# check, a local bare repository as `origin`, a `gh` shim on bin/ that records
# `gh pr create` instead of calling GitHub, and an intake idea.
set -euo pipefail
dir=${1:?usage: make_fixture.sh DIR}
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
cat > bin/gh <<'SH'
#!/usr/bin/env bash
# Test double for the GitHub CLI: records pull requests instead of opening them.
log="$(dirname "$0")/../.gh-calls.log"
printf '%q ' "$@" >> "$log"; echo >> "$log"
if [ "${1:-}" = pr ] && [ "${2:-}" = create ]; then
  n=$(grep -c '^pr create' "$log" || true)
  echo "https://github.invalid/example/textkit/pull/$n"
  exit 0
fi
echo "gh test double: only 'pr create' is supported" >&2
exit 1
SH
chmod +x bin/gh
printf '.gh-calls.log\n__pycache__/\n' > .gitignore

git init -q -b main
"$yanf" init >/dev/null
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
git init -q --bare "$dir.origin.git"
git remote add origin "$dir.origin.git"
git -c push.negotiate=false push -q -u origin main 2>/dev/null
echo "$dir"
