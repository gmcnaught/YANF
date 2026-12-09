#!/usr/bin/env bash
# Build the workspace for the probe-environment eval case: a minimal YANF
# project. `claude plugin eval --scaffold` runs this in the run's empty
# workspace. It leaves a git repository on `main` with one commit and yanf
# initialized with the markdown tracker. Nothing else.
#
# The workspace's yanf.toml is what stops the engine's and the hook's search
# for a project root, so the run's `yanf` commands act on the workspace.
#
# The engine is this checkout's core plugin, found from this script's own path.
# Its path is written to .git/yanf-scaffold.log and to stderr.
set -euo pipefail

case_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
engine=$case_dir/../../../plugins/yanf/bin/yanf

if [ ! -x "$engine" ]; then
  echo "scaffold.sh: the engine isn't an executable file: $engine" >&2
  exit 1
fi
export YANF_ACTOR=Fixture
git init -q -b main
"$engine" init --tracker markdown >/dev/null
git add -A
git -c user.name=Fixture -c user.email=fixture@example.invalid commit -q -m "probe fixture"
printf 'engine=%s\ncase_dir=%s\n' "$engine" "$case_dir" > .git/yanf-scaffold.log
echo "scaffold.sh: engine $engine" >&2
