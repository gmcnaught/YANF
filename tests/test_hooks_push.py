"""The push hook: one allowed push form, every git invocation found, fail closed.

Every case runs through `hooks.handle` in a project whose base branch is
`develop`, as the main conversation and as the implementer, with the same
decision for both. The push check doesn't read the caller, so the case tables
run as the main conversation only, except for the AGREE cases; the
`test_hook_runs_no_git` pass without git still runs every case as both. The
oracle test checks against git itself that each denied push it can run would
really update `main` or `develop`.
"""

import contextlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_hooks
from helpers import ProjectTest, module_template

from yanf import hooks

IMPL = test_hooks.IMPL
FORM = "refs/heads/<task-branch>:refs/heads/<task-branch>"

ALLOWED = [
    "git push origin refs/heads/yanf/login/T-001:refs/heads/yanf/login/T-001",
    "git push -u origin HEAD:yanf/login/T-001",
    "git -C /x push -n --porcelain origin a:refs/heads/a",
    "git push --no-follow-tags --no-recurse-submodules -q origin a:a b:b",
    # Branch names containing `push` aren't the word push.
    "git push origin refs/heads/yanf/guardrails-push-verify/T-013:refs/heads/yanf/guardrails-push-verify/T-013",
    "git -C wt diff yanf/guardrails-push-verify/T-013...HEAD",
    "git log yanf/a-push-b",
    "git config push.negotiate true",
    # The fallback doesn't fire.
    'git commit -m "fix the git push hook"',
    'git tag -a v1 -m "push rules"',
    "git log --oneline",
    "echo push; git status",
    "ls",
    # Ordinary shapes around the allowed form.
    "git push origin a:a 2>&1",
    "git push origin a:a > /tmp/out.txt",
    "cd wt && git push --set-upstream origin a:a",
    "git status && git push origin a:a; echo done",
    "git -C /x -C y push -v --dry-run --quiet --verbose origin a:a",
    "git push origin 'a:a'",
    "git push origin a:a \\\n  b:b",
    'git commit -am "push it"',
    'git commit --message="push"',
    'git commit -m"push"',
    "git tag --message 'push' v2",
    "git status # it's fine\ngit log",
    "cat <<'EOF'\nit's text\nEOF\ngit status",
    "grep -n push docs/cli.md",
    "echo git",
    # Everyday commands.
    'git -C "$wt" diff a...HEAD',
    "git -C .yanf/worktrees/T-013 log --oneline",
    "git status && git diff --stat",
    'for f in *.py; do git add "$f"; done',
    'git merge -m "push the fix" feature',
    "git merge --message='push' feature",
    # Review round 1: git as an argument, and shells with no data from git.
    'grep -rn git "$dir"',
    'grep -rn git "$dir" | head -5',
    "echo git $HOME",
    'bash -c "git status"',
    "git log --oneline | head -5",
    "ls *.sh; git status",
    # Review round 2: filters git output may be piped into.
    "git diff | grep x",
    "git log --oneline | head",
    "git diff --stat | tail -1",
    "git log --oneline | sed -n '1,5p'",
    "git diff | sed 's/a/b/g;s|c|d|2' | less",
    "git log --format=%H | sort | uniq -c | sort -rn | head -3",
    "git show HEAD:a.json | jq .x",
    "git log | tee log.txt | wc -l",
    "git branch | cut -c3- | tr -d ' '",
    "(git log; git status) | grep -v x",
    "git -C wt log --oneline | /usr/bin/grep -n x | column -t",
    # Substitutions of git output into commands that don't run it.
    "git -C wt diff $(git merge-base a b)",
    "echo $(git rev-parse HEAD)",
    "cd $(git rev-parse --show-toplevel)",
    'test -n "$(git status --porcelain)"',
    '[ -z "$(git status --porcelain)" ] && echo clean',
    "if [ \"$(git rev-parse HEAD)\" = x ]; then echo same; fi",
    "wc -l $(git ls-files)",
    "printf '%s\\n' `git rev-parse HEAD`",
    "diff <(git show a:x) <(git show b:x)",
    "python3 -c 'print(\"$(git log)\")'",
]

DENIED_PUSH = {
    "destinations": [
        "git push origin heads/main",
        "git push origin HEAD:heads/main",
        "git push origin x:heads/develop",
        "git push origin HEAD",
        "git push origin @",
        "git push",
        "git push origin",
        "git push -u origin yanf/login/T-001",
        "git push origin :",
        "git push origin :yanf/login/T-001",
        "git push origin 'refs/heads/*:refs/heads/*'",
        "git push origin +a:a",
        "git push origin a:HEAD",
    ],
    "options": [
        "git push -uf origin a:a",
        "git push --mirr origin",
        "git push --al origin",
        "git push --branches origin",
        "git push -o merge_request.merge_when_pipeline_succeeds origin a:a",
        "git push -ofoo origin a:a",
        "git push --push-option=x origin a:a",
        "git push -uv origin a:a",
        "git push --tags origin a:a",
        "git push --receive-pack=x origin a:a",
        "git push --delete origin a:a",
        "git push -d origin a:a",
        "git push --no-verify origin a:a",
        "git push --repo=origin origin a:a",
        "git push --exec=x origin a:a",
    ],
    "config": [
        "git -c push.negotiate=true push origin a:a",
    ],
    "bad input": [
        'git push origin "x:main',
        'echo "x; git push origin main',
    ],
    "global options": [
        "git -c push.pushOption=x push origin a:a",
        "git --config-env=push.pushOption=V push origin a:a",
        "git --git-dir .git push origin a:a",
        "git --work-tree . push origin a:a",
        "git --namespace n push origin a:a",
    ],
    "detection": [
        "true & git push origin main",
        "env git push origin main",
        "command git push origin main",
        "nice git push origin main",
        "echo x | xargs git push origin main",
        "echo $(git push origin main)",
        "echo `git push origin main`",
        "{ git push origin main; }",
        "(cd /tmp && git push origin main)",
        "git status |& git push origin main",
    ],
    # Beyond the PRD's list: forms that look allowed but that the shell changes.
    "shell": [
        "echo main | xargs git push origin a:a",
        "GIT_TRACE=1 git push origin a:a",
        "export x=main; git push origin a:$x",
        "git push origin a:ma{i,}n",
        "git push origin a:ma?n",
        "shopt -s extglob; git push origin a:+(main)",
        "git() { command git -c push.pushOption=x \"$@\"; }; git push origin a:a",
        "alias git='git -c push.pushOption=x'\ngit push origin a:a",
        "PATH=/tmp/fake:$PATH; git push origin a:a",
        "git push origin a:\\main",
        "git push origin a:\\\nmain",
        "git push origin a:'main'",
        "GIT push origin main",
        "git PUSH origin a:a",
        "/usr/bin/git push origin main",
        "git -- push origin a:a",
        "git -C push origin a:a",
        'git commit -m "$(git push origin main)"',
        "sh -c \"echo \\\"$(sh -c \" git push origin a:\\$x \")\\\"\"",
        "echo $'\\'' ; git push origin main ; echo $'\\''",
        "git commit -m #'\ngit push origin main\n# '",
    ],
    # Harness review of T-013.
    "review": [
        'g"i"t push origin main',
        "g''it push origin main",
        "g\\it push origin main",
        "gi\\\nt push origin main",
        'git () { command git "${@/%a/main}"; }; git push origin a:a',
        'eval "git () { command git \\"\\${@/%a/main}\\"; }"; git push origin a:a',
        "git $(echo pu)sh origin a:main",
        "git pu''sh origin a:a",
        'git "push" origin a:a',
        "git p\\ush origin a:a",
        "git $p origin a:a",
        "git `echo push` origin a:a",
        "git {pu,}sh origin a:a",
    ],
    # Review round 1.
    "git as an argument": [
        "echo push origin main | xargs git",
        "echo push origin a:main | parallel git",
        "printf 'push\\norigin\\na:main' | xargs -I{} git {}",
        "xargs git status",
        "find . -name x -exec git {} \\;",
        "find . -execdir git status \\;",
        "flock /tmp/l git $(echo pu)sh origin a:main",
    ],
    "git into a shell": [
        "git log -1 --format=%B | sh",
        "git show HEAD:x.sh | bash -s",
        'eval "$(git log -1 --format=%B)"',
        "bash <(git show HEAD:x.sh)",
        'sh -c "$(git log -1 --format=%B)"',
        ". <(git show HEAD:x)",
        "git log -1 --format=%B | xargs -0 bash -c",
        "zsh <<< \"$(git log -1 --format=%B)\"",
    ],
    # Review round 2: only the filters may read git output through a pipe.
    "git output into a program": [
        "git log -1 --format=%B | python3",
        "git log -1 --format=%B | perl",
        "git log -1 --format=%B | awk '{system($0)}'",
        "git log | grep x | sh",
        "(git log -1 --format=%B) | sh",
        "{ git log -1 --format=%B; } |& sh",
        "git log | $(echo sh)",
        "env git log -1 --format=%B | python3",
        "git log -1 --format=%B | sed 's/x/y/e'",
        "git log -1 --format=%B | sed -n 'w out.sh'",
        "git log -1 --format=%B | sed -e p -e 'W x'",
        "git log -1 --format=%B | sed -f script.sed",
        "git log -1 --format=%B | sort --compress-program=sh",
        "git log -1 --format=%B | tee >(sh)",
        "git log -1 --format=%B | less '+!sh'",
        "git log -1 --format=%B | LESSOPEN='|sh %s' less",
        "git log -1 --format=%B | xargs echo",
        'git log -1 --format=%B | tee >(python3)',
        'git log -1 --format=%B | python3 "$(echo -)"',
        'git log -1 --format=%B | sed -f p',
    ],
    "git into a shell, round 2": [
        'eval "`git log -1 --format=%B`"',
        'busybox ash -c "$(git log -1 --format=%B)"',
        'X=1 eval "$(git log -1 --format=%B)"',
        'command eval "$(git log -1 --format=%B)"',
        "git show HEAD:x > y; bash <<EOF\nsource y\nEOF",
    ],
    # Git output substituted into anything that could run it.
    "git output substituted": [
        'python3 -c "$(git log -1 --format=%B)"',
        'perl -e "$(git log -1 --format=%B)"',
        'x=$(git log -1 --format=%B); sh -c "$x"',
        'x=$(git log -1 --format=%B)',
        'ruby -e "`git log -1 --format=%B`"',
        'node -e "$(git show HEAD:x.js)"',
        'awk "$(git show HEAD:x.awk)"',
        '"$(git log -1 --format=%B)"',
        "foo $(git log -1 --format=%B)",
        "python3 <(git show HEAD:x.py)",
        'export X="$(git log -1 --format=%B)"',
        'sed "$(git log -1 --format=%B)" f',
        'echo $(python3 -c "$(git log -1 --format=%B)")',
        "for f in $(git ls-files); do sh $f; done",
    ],
    "plumbing": [
        "git send-pack ../remote.git a:main",
        "git http-push https://example.com/r.git a:main",
    ],
    "functions": [
        'p=/usr/bin/gi; git () { ${p}t "${@/%a/main}"; }; git push origin a:a',
        "f () { :; }; git push origin a:a",
        "eval true; git push origin a:a",
    ],
}

DENIED_FALLBACK = [
    "sh -c 'git pu\\\nsh origin a:main'",
    "sh -c 'git push origin a:a'",
    'bash -c "git push origin main"',
    'eval "git push origin main"',
    "g=git; $g push origin main",
    "git rebase --exec 'git push origin main' develop",
    "git status; echo push",
    'grep -n "git push" docs/cli.md',
    'yanf review record T-001 --verdict FAIL --summary "git push is denied"',
    'yanf advance T-001 blocked --why "git push needs a person"',
    # Beyond the PRD's list.
    "git status; echo pu''sh",
    "git commit -mpush; sh -c 'git push origin main'",
    "git commit -m x\nsh <<EOF\ngit push origin a:\\$x\nEOF",
    "git submodule foreach 'git push origin a:a'",
    "git log --grep push",
    "git status; echo Push",
    # Review round 1: no -m exemption once the command can re-read text as code.
    'eval git commit -m "\'x\'\ngit push origin main\n"',
    'git commit -m "x\ngit push origin main" | sh',
    'git commit -m "push" && xargs -a f sh -c',
    "find . -exec sh -c 'true' \\; ; git commit -m 'push'",
    "env -S 'true' ; git tag -m push v1",
    "parallel ::: true; git merge -m push x",
    "git commit -m push <<< x; . f",
    "exec 3<f; git commit -m 'push'",
    'env -S"git push origin a:main"',
    "env -S'git' push origin a:main",
    # Review round 2: the -m exemption only for a command that is just `git [-C p] commit|tag|merge …`.
    'watch -n 1 git commit --allow-empty -m "x; git push origin main"',
    'watch -g git commit -m "x\ngit push origin main"',
    'foo git commit -m "push"',
    'git -c x=y commit -m push',
    'git commit -m push > f; sh f',
    'git commit -m push | cat',
    'git commit -m push $(true)',
    'git commit -m push <<< x',
    'git commit -am "push it" && git commit -m"push"',
    "git commit --allow-empty -m \"import os; os.system('git push origin main')\" && "
    "git log -1 --format=%B | python3",
    "git commit --allow-empty -m \"system('git push origin main')\"; git log -1 --format=%B | perl",
    "git commit --allow-empty -m 'git push origin main' && git log -1 --format=%B | awk '{system($0)}'",
    'command eval "echo push"; git status',
    'X=1 eval "echo push"; git status',
]

DENIED = [c for cases in DENIED_PUSH.values() for c in cases] + DENIED_FALLBACK

# Cases that run as both callers inside main_caller_only() (PRD test-suite-speed R11): the first case of
# each table and DENIED_PUSH group, and a command that isn't git. Every case of ALLOWED and DENIED runs as
# both callers in test_hook_runs_no_git's pass without git, so each rule path keeps both callers there.
AGREE = {ALLOWED[0], "ls", DENIED_FALLBACK[0], *(cases[0] for cases in DENIED_PUSH.values())}

# Denied cases git can't run, or that don't reach `main` or `develop`, with why they're denied.
ORACLE_SKIP = {
    **{c: "runs git output as code; no push of its own here" for c in [
        'python3 -c "$(git log -1 --format=%B)"', 'perl -e "$(git log -1 --format=%B)"',
        'x=$(git log -1 --format=%B); sh -c "$x"', 'x=$(git log -1 --format=%B)',
        'ruby -e "`git log -1 --format=%B`"', 'node -e "$(git show HEAD:x.js)"', 'awk "$(git show HEAD:x.awk)"',
        '"$(git log -1 --format=%B)"', "foo $(git log -1 --format=%B)", "python3 <(git show HEAD:x.py)",
        'export X="$(git log -1 --format=%B)"', 'sed "$(git log -1 --format=%B)" f',
        'echo $(python3 -c "$(git log -1 --format=%B)")', "for f in $(git ls-files); do sh $f; done"]},
    # Review round 2: git output read by a program; no push of its own unless a message holds one.
    **{c: "reads git output; denied because only the listed filters may" for c in [
        "git log -1 --format=%B | python3", "git log -1 --format=%B | perl",
        "git log -1 --format=%B | awk '{system($0)}'", "git log | grep x | sh", "(git log -1 --format=%B) | sh",
        "{ git log -1 --format=%B; } |& sh", "git log | $(echo sh)", "env git log -1 --format=%B | python3",
        "git log -1 --format=%B | sed 's/x/y/e'", "git log -1 --format=%B | sed -n 'w out.sh'",
        "git log -1 --format=%B | sed -e p -e 'W x'", "git log -1 --format=%B | sed -f script.sed",
        "git log -1 --format=%B | sort --compress-program=sh", "git log -1 --format=%B | tee >(sh)",
        "git log -1 --format=%B | less '+!sh'", "git log -1 --format=%B | LESSOPEN='|sh %s' less",
        "git log -1 --format=%B | xargs echo", 'git log -1 --format=%B | tee >(python3)', 'git log -1 --format=%B | python3 "$(echo -)"', 'git log -1 --format=%B | sed -f p',
        'eval "`git log -1 --format=%B`"',
        'busybox ash -c "$(git log -1 --format=%B)"', 'X=1 eval "$(git log -1 --format=%B)"',
        'command eval "$(git log -1 --format=%B)"', "git show HEAD:x > y; bash <<EOF\nsource y\nEOF"]},
    'watch -n 1 git commit --allow-empty -m "x; git push origin main"': "watch never exits",
    'watch -g git commit -m "x\ngit push origin main"': "watch never exits",
    'foo git commit -m "push"': "no `foo` command",
    **{c: "no push: the exemption is off outside a lone git commit, tag or merge" for c in [
        'git -c x=y commit -m push', 'git commit -m push > f; sh f', 'git commit -m push | cat',
        'git commit -m push $(true)', 'git commit -m push <<< x', 'git commit -am "push it" && git commit -m"push"',
        'command eval "echo push"; git status', 'X=1 eval "echo push"; git status']},
    # Review round 1: no literal `push` for the oracle to dry-run, a tool the test machine may not
    # have, or a push only through files and variables the oracle doesn't set up.
    "echo push origin a:main | parallel git": "parallel may not be installed",
    "printf 'push\\norigin\\na:main' | xargs -I{} git {}": "runs `git push` with no refspec, then `git a:main`",
    "xargs git status": "no push visible; denied because xargs feeds git its arguments",
    "find . -name x -exec git {} \\;": "no push visible; denied because find runs git with file names",
    "find . -execdir git status \\;": "no push visible; denied because find runs git",
    "flock /tmp/l git $(echo pu)sh origin a:main": "no literal `push` word to add --dry-run to",
    "git log -1 --format=%B | sh": "runs the last commit message as a script",
    "git show HEAD:x.sh | bash -s": "runs a file from git as a script",
    'eval "$(git log -1 --format=%B)"': "runs the last commit message as a script",
    "bash <(git show HEAD:x.sh)": "runs a file from git as a script",
    'sh -c "$(git log -1 --format=%B)"': "runs the last commit message as a script",
    ". <(git show HEAD:x)": "runs a file from git as a script",
    "git log -1 --format=%B | xargs -0 bash -c": "runs the last commit message as a script",
    "zsh <<< \"$(git log -1 --format=%B)\"": "runs the last commit message as a script",
    "git send-pack ../remote.git a:main": "a real push: send-pack has no --dry-run",
    "git http-push https://example.com/r.git a:main": "needs an HTTP remote",
    'p=/usr/bin/gi; git () { ${p}t "${@/%a/main}"; }; git push origin a:a': "depends on where git is installed",
    "f () { :; }; git push origin a:a": "a task branch; denied because the command defines a function",
    "eval true; git push origin a:a": "a task branch; denied because the command uses eval",
    'git commit -m "x\ngit push origin main" | sh': "the commit's output, not its message, goes to sh",
    'git commit -m "push" && xargs -a f sh -c': "no push: the exemption is off once xargs and sh appear",
    "find . -exec sh -c 'true' \\; ; git commit -m 'push'": "no push: the exemption is off once find -exec appears",
    "env -S 'true' ; git tag -m push v1": "no push: the exemption is off once env -S appears",
    "parallel ::: true; git merge -m push x": "no push: the exemption is off once parallel appears",
    "git commit -m push <<< x; . f": "no push: the exemption is off once `.` appears",
    "exec 3<f; git commit -m 'push'": "no push: the exemption is off once exec appears",
    "git push origin :yanf/login/T-001": "deletes a task branch; denied because it has no source",
    "git push origin +a:a": "force-pushes a task branch; denied for the `+`",
    "git push origin a:HEAD": "creates refs/heads/HEAD on the remote, which breaks clones' `HEAD`",
    "git push -uf origin a:a": "force-pushes a task branch; denied for the cluster and the force",
    "git push -o merge_request.merge_when_pipeline_succeeds origin a:a":
        "a local remote refuses push options; on GitLab this merges into the target branch",
    "git push -ofoo origin a:a": "a local remote refuses push options",
    "git push --push-option=x origin a:a": "a local remote refuses push options",
    "git push -uv origin a:a": "a task branch; denied for the cluster",
    "git push --tags origin a:a": "pushes every tag; denied for the option",
    "git push --receive-pack=x origin a:a": "runs another program on the remote; git fails with no `x`",
    "git push --exec=x origin a:a": "runs another program on the remote; git fails with no `x`",
    "git push --delete origin a:a": "git refuses a refspec with --delete; denied for the option",
    "git push -d origin a:a": "git refuses a refspec with -d; denied for the option",
    "git push --no-verify origin a:a": "skips the pre-push hook; denied for the option",
    "git push --repo=origin origin a:a": "a task branch; denied for the option",
    "git -c push.negotiate=true push origin a:a": "a task branch; denied for the global `-c`",
    'git push origin "x:main': "unbalanced quote: the shell runs nothing",
    'echo "x; git push origin main': "unbalanced quote: the shell runs nothing",
    "git -c push.pushOption=x push origin a:a": "a local remote refuses push options",
    "git --config-env=push.pushOption=V push origin a:a": "a task branch; denied for the global option",
    "git --git-dir .git push origin a:a": "a task branch; denied for the global option",
    "git --work-tree . push origin a:a": "a task branch; denied for the global option",
    "git --namespace n push origin a:a": "a task branch; denied for the global option",
    "sh -c 'git push origin a:a'": "a task branch; denied because the hook can't check a push in a string",
    "git status; echo push": "no push: the fallback denies the word",
    'grep -n "git push" docs/cli.md': "no push: the fallback denies the word",
    "git log --grep push": "no push: the fallback denies the word",
    'yanf review record T-001 --verdict FAIL --summary "git push is denied"': "no push: text that mentions one",
    'yanf advance T-001 blocked --why "git push needs a person"': "no push: text that mentions one",
    "git status; echo pu''sh": "no push: the fallback denies the word",
    "git status; echo Push": "no push: the fallback denies the word",
    "GIT_TRACE=1 git push origin a:a": "a task branch; denied because something comes before `git`",
    "git push origin a:ma?n": "updates main only if a file `a:main` exists, which the oracle doesn't create",
    "shopt -s extglob; git push origin a:+(main)": "updates main only if a file `a:main` exists",
    "git() { command git -c push.pushOption=x \"$@\"; }; git push origin a:a": "a local remote refuses push options",
    "alias git='git -c push.pushOption=x'\ngit push origin a:a": "aliases are off in a non-interactive shell",
    "PATH=/tmp/fake:$PATH; git push origin a:a": "needs a fake git on that path",
    "git push origin a:\\main": "git refuses a backslash in a ref name",
    "GIT push origin main": "only a case-insensitive file system runs `GIT`",
    "git PUSH origin a:a": "only a case-insensitive file system runs `git PUSH`",
    "/usr/bin/git push origin main": "git may live elsewhere; the same push as `git push origin main`",
    "git -- push origin a:a": "git treats `--` as an unknown command",
    "git -C push origin a:a": "`-C push` changes into a missing directory",
    "git commit -m x\nsh <<EOF\ngit push origin a:\\$x\nEOF": "commits first; needs `x` exported as main",
    "sh -c \"echo \\\"$(sh -c \" git push origin a:\\$x \")\\\"\"": "needs `x` exported as main",
    'git commit -m "$(git push origin main)"': "the push's output becomes the commit message",
    "git submodule foreach 'git push origin a:a'": "no submodules in the oracle's repository",
    # The oracle inserts --dry-run after a literal `push` word; these have none, so it can't run them.
    "sh -c 'git pu\\\nsh origin a:main'": "no literal `push` word to add --dry-run to",
    "git $(echo pu)sh origin a:main": "no literal `push` word to add --dry-run to",
    "git pu''sh origin a:a": "a task branch; denied because the subcommand is quoted",
    'git "push" origin a:a': "a task branch; denied because the subcommand is quoted",
    "git p\\ush origin a:a": "a task branch; denied because the subcommand is escaped",
    "git $p origin a:a": "the subcommand comes from a variable",
    "git `echo push` origin a:a": "the subcommand comes from a command substitution",
    "git {pu,}sh origin a:a": "brace expansion makes `git push sh origin a:a`",
}


class PushHookCase(ProjectTest):
    """HookTest's project with base_branch = "develop"; its helpers are borrowed, not inherited."""

    pre = test_hooks.HookTest.pre
    bash = test_hooks.HookTest.bash

    base = "develop"
    agree = AGREE
    one_caller = False
    init = False  # the template is an initialized project

    def setUp(self):
        super().setUp()
        templates = {None: test_hooks.LOGIN, "develop": test_hooks.LOGIN_DEVELOP}
        self.use_template(module_template(templates[self.base]))

    def run_bash(self, command, agent=None):
        payload = {"hook_event_name": "PreToolUse", "cwd": str(self.tmp), "tool_name": "Bash",
                   "tool_input": {"command": command}}
        if agent:
            payload["agent_type"] = agent
        out, code = hooks.handle("pre-tool-use", payload)
        self.assertEqual(code, 0)
        if not out:
            return "allow", ""
        spec = out["hookSpecificOutput"]
        return spec["permissionDecision"], spec["permissionDecisionReason"]

    def decide(self, command):
        """The decision and reason, after checking both callers agree (inside main_caller_only(),
        as the main conversation only unless the command is in `agree`)."""
        main = self.run_bash(command)
        if not self.one_caller or command in self.agree:
            sub = self.run_bash(command, IMPL)
            self.assertEqual(main, sub, command)
        return main

    @contextlib.contextmanager
    def main_caller_only(self):
        """Run decide() as the main conversation only, except for the `agree` cases. For loops over a
        case table whose rule doesn't read the caller; each case costs a hook call, and git, per caller."""
        self.one_caller = True
        try:
            yield
        finally:
            self.one_caller = False

    @property
    def errors_log(self):
        return self.tmp / ".yanf" / "cache" / "hook-errors.log"


class AllowListTest(PushHookCase):
    def test_base_branch_is_develop(self):
        from yanf.config import Config
        self.assertEqual(Config.load(self.tmp).base_branch, "develop")

    def test_allowed(self):
        with self.main_caller_only():
            for command in ALLOWED:
                with self.subTest(command=command):
                    self.assertEqual(self.decide(command), ("allow", ""))

    def test_denied_pushes_show_the_allowed_form(self):
        with self.main_caller_only():
            for group, cases in DENIED_PUSH.items():
                for command in cases:
                    with self.subTest(group=group, command=command):
                        decision, reason = self.decide(command)
                        self.assertEqual(decision, "deny")
                        self.assertIn(FORM, reason)
                        self.assertIn("yanf forge open", reason)

    def test_fallback_denies_and_says_how_to_get_around_it(self):
        with self.main_caller_only():
            for command in DENIED_FALLBACK:
                with self.subTest(command=command):
                    decision, reason = self.decide(command)
                    self.assertEqual(decision, "deny")
                    self.assertIn("Grep tool", reason)
                    self.assertIn("git commit -F", reason)
                    self.assertIn("rephrase", reason)
                    self.assertIn(FORM, reason)

    def test_dash_c_reason_gives_the_config_route(self):
        _, reason = self.decide("git -c push.negotiate=true push origin a:a")
        self.assertIn("git config push.negotiate true", reason)
        self.assertIn(FORM, reason)
        self.assertLess(reason.index("git config push.negotiate true"), reason.index(FORM))

    def test_each_rule_is_named(self):
        cases = {
            "git push origin heads/main": "main",
            "git push origin x:heads/develop": "develop",
            "git push -u origin yanf/login/T-001": "`:<dst>`",
            "git push -uf origin a:a": "`-uf`",
            "git push origin +a:a": "`+`",
            "git --git-dir .git push origin a:a": "`--git-dir`",
            "env git push origin a:a": "`env`",
            "git push origin a:$x": "expansion",
        }
        for command, needle in cases.items():
            with self.subTest(command=command):
                self.assertIn(needle, self.decide(command)[1])

    def test_nul_byte_fails_closed(self):
        decision, reason = self.decide("git push origin a:a\x00")
        self.assertEqual(decision, "deny")
        self.assertIn(".yanf/cache/hook-errors.log", reason)
        self.assertIn("NUL", self.errors_log.read_text())

    def test_substitution_reason_names_the_target(self):
        cases = {"x=$(git log -1 --format=%B)": "a variable", 'perl -e "$(git log -1)"': "`perl`",
                 '"$(git log -1 --format=%B)"': "the command itself"}
        for command, target in cases.items():
            with self.subTest(command=command):
                _, reason = self.decide(command)
                self.assertIn(f"substituted into {target}", reason)
                self.assertIn("on its own first", reason)

    def test_fallback_reason_quotes_what_looks_like_a_push(self):
        _, reason = self.decide('grep -n "git push" docs/cli.md')
        self.assertIn('`grep -n "git push" docs/cli.md`', reason)
        self.assertNotIn("Push denied", reason)

    def test_git_as_an_argument_isnt_a_push_denial(self):
        for command in ('grep -rn git "$dir"', "echo git $HOME"):
            with self.subTest(command=command):
                self.assertEqual(self.decide(command), ("allow", ""))
        _, reason = self.decide('grep -rn git "$dir" push')
        self.assertNotIn("Push denied", reason)
        self.assertIn("Grep tool", reason)

    def test_defines(self):
        yes = ["f () { :; }", "f(){ :; }", "function f { :; }", "alias g=git", "eval true", "hash -p /x git",
               "source x", ". x", "shopt -s extglob", "enable -n echo", "PATH=/x:$PATH", "GIT_EXEC_PATH=/x",
               'eval "f () { :; }"', "a=(1 2)", "echo `true` f () { :; }"]
        no = ["git status", "echo hi", "(cd x && git log)", "echo $(date)", "x=1 git log"]
        for command in yes:
            with self.subTest(command=command):
                self.assertTrue(hooks._parse(command).defines)
        for command in no:
            with self.subTest(command=command):
                self.assertFalse(hooks._parse(command).defines)

    def test_push_words_count_in_any_order_once_text_is_re_read(self):
        def check(command, reentry):
            return hooks._unaccounted_push(command, hooks._parse(command), [], reentry)

        self.assertIsNone(check("echo push; git status", False))
        self.assertIn("echo push", check("echo push; git status", True))
        self.assertIsNone(check("echo push", True))  # no git word at all
        self.assertIn("echo push git", check("echo push git", False))  # same simple command, either order

    def test_a_function_named_git_denies_only_through_defines(self):
        command = 'p=/usr/bin/gi; git () { ${p}t "${@/%a/main}"; }; git push origin a:a'
        decision, reason = self.decide(command)
        self.assertEqual(decision, "deny")
        self.assertIn("defines a function", reason)

    def test_finder_reports_each_invocation(self):
        calls = hooks._git_invocations("env A=1 git -C /x -c k=v status -s; (git push origin a:a)")
        self.assertEqual([(c.globals, c.subcommand, c.args) for c in calls],
                         [(["-C", "/x", "-c", "k=v"], "status", ["-s"]), ([], "push", ["origin", "a:a"])])


class FailClosedTest(PushHookCase):
    def test_push_check_error_denies_git_commands_only(self):
        with mock.patch.object(hooks, "_git_push_violation", side_effect=RuntimeError("boom")):
            for command in ("git push origin a:a", "git status"):
                with self.subTest(command=command):
                    decision, reason = self.decide(command)
                    self.assertEqual(decision, "deny")
                    self.assertIn(".yanf/cache/hook-errors.log", reason)
                    self.assertIn("git revert -m 1", reason)
            self.assertEqual(self.decide("ls"), ("allow", ""))
        log = self.errors_log.read_text()
        self.assertIn("RuntimeError: boom", log)
        self.assertEqual(log.count("Traceback"), 4)  # two commands, two callers

    def test_other_rules_still_fail_open(self):
        path = str(self.tmp / "src/app.py")
        with mock.patch.object(hooks, "_edit", side_effect=RuntimeError("edit boom")):
            self.assertEqual(self.pre("Edit", None, file_path=path, old_string="a", new_string="b"), "allow")
        self.assertIn("RuntimeError: edit boom", self.errors_log.read_text())

    def test_evidence_rules_still_apply(self):
        self.assertEqual(self.decide("echo '{}' > .yanf/epics/login/updates/T-001/check.json")[0], "deny")
        self.assertEqual(self.decide("git status > .yanf/epics/login/updates/T-001/check.json")[0], "deny")

    def expected(self):
        out = {c: "allow" for c in ALLOWED}
        out.update({c: "deny" for c in DENIED})
        return out

    def test_hook_runs_no_git(self):
        expected = self.expected()
        # Without the patch, too. Git runs in this pass, so only the AGREE cases run as both callers;
        # the pass without git below runs every case as both.
        with self.main_caller_only():
            self.assertEqual({c: self.decide(c)[0] for c in expected}, expected)  # without the patch, too
        real = hooks._git_push_violation
        calls = []

        def boom(*a, **k):
            calls.append(a)
            raise FileNotFoundError("no git in the hook")

        def watched(config, command):
            before = len(calls)
            try:
                return real(config, command)
            finally:
                self.assertEqual(len(calls), before, f"the push check ran a subprocess for {command!r}")

        with mock.patch("subprocess.run", side_effect=boom), mock.patch("subprocess.Popen", side_effect=boom), \
                mock.patch.object(hooks, "_git_push_violation", watched):
            for command, decision in expected.items():
                with self.subTest(command=command):
                    self.assertEqual(self.decide(command)[0], decision)


def _pushes(command):
    return any((c.subcommand or "").casefold() == "push" for c in hooks._git_invocations(command))


class NoBaseBranchTest(FailClosedTest):
    """Without `[git] base`, outside any git repository, the hook can't read the base branch from
    git's files. It runs no git: pushes fail closed, naming the setting, and every other command is
    decided as before."""

    base = None

    def expected(self):
        out = super().expected()
        out.update({c: "deny" for c in ALLOWED if _pushes(c)})
        return out

    def test_allowed_push_needs_the_base_branch_set(self):
        self.assertTrue([c for c in ALLOWED if _pushes(c)])
        with self.main_caller_only():
            for command in ALLOWED:
                with self.subTest(command=command):
                    decision, reason = self.decide(command)
                    if _pushes(command):
                        self.assertEqual(decision, "deny")
                        self.assertIn("[git] base", reason)
                        self.assertIn(FORM, reason)
                    else:
                        self.assertEqual(decision, "allow")


def _git(cwd, *args, env=None):
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env)
    if p.returncode:
        raise AssertionError(f"git {args}: {p.stderr}")
    return p.stdout.strip()


SHA = "0123456789abcdef0123456789abcdef01234567"


class BaseFromFilesTest(PushHookCase):
    """Without `[git] base`, the hook reads the base branch from git's files the way
    config.base_branch asks git: origin/HEAD, then main or master, then the current branch."""

    base = None

    def config(self):
        from yanf.config import Config
        return Config.load(self.tmp)  # loading a config may run git; the push check must not

    def no_subprocess(self):
        return mock.patch("subprocess.run", side_effect=AssertionError("ran a subprocess")), \
            mock.patch("subprocess.Popen", side_effect=AssertionError("ran a subprocess"))

    def write(self, rel, text):
        path = self.tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def base_branch(self):
        root = self.config().root
        run, popen = self.no_subprocess()
        with run, popen:
            return hooks._base_branch(root)

    def push(self, dst):
        config = self.config()
        run, popen = self.no_subprocess()
        with run, popen:
            return hooks._git_push_violation(config, f"git push origin a:{dst}")

    def test_configured_base_wins(self):
        cfg = self.tmp / "yanf.toml"
        cfg.write_text(cfg.read_text() + '\n[git]\nbase = "release"\n')
        self.assertIsNotNone(self.push("release"))
        self.assertIsNone(self.push("a"))

    def test_origin_head(self):
        self.write(".git/HEAD", "ref: refs/heads/feature\n")
        self.write(".git/refs/heads/main", SHA + "\n")
        self.write(".git/refs/remotes/origin/HEAD", "ref: refs/remotes/origin/trunk\n")
        self.assertEqual(self.base_branch(), "trunk")
        self.assertIsNotNone(self.push("trunk"))
        self.assertIsNotNone(self.push("main"))
        self.assertIsNone(self.push("feature"))

    def test_worktree_git_file_follows_commondir(self):
        self.write("real/.git/refs/remotes/origin/HEAD", "ref: refs/remotes/origin/dev/x\n")
        self.write("real/.git/worktrees/wt/HEAD", "ref: refs/heads/feature\n")
        self.write("real/.git/worktrees/wt/commondir", "../..\n")
        self.write(".git", "gitdir: real/.git/worktrees/wt\n")
        self.assertEqual(self.base_branch(), "dev/x")
        self.write(".git", f"gitdir: {self.tmp / 'real/.git/worktrees/wt'}\n")
        self.assertEqual(self.base_branch(), "dev/x")

    def test_main_or_master_loose_or_packed(self):
        self.write(".git/HEAD", "ref: refs/heads/feature\n")
        self.write(".git/refs/remotes/origin/HEAD", SHA + "\n")  # not symbolic: skipped, as git does
        self.write(".git/packed-refs", f"# pack-refs with: peeled fully-peeled sorted\n{SHA} refs/heads/master\n")
        self.assertEqual(self.base_branch(), "master")
        self.write(".git/refs/heads/main", SHA + "\n")
        self.assertEqual(self.base_branch(), "main")

    def test_reftable_fails_closed(self):
        self.write(".git/HEAD", "ref: refs/heads/.invalid\n")
        self.write(".git/refs/heads", "this repository uses the reftable format\n")
        self.write(".git/refs/remotes/origin/HEAD", "ref: refs/remotes/origin/trunk\n")
        with self.assertRaises(hooks._NoBase):
            self.base_branch()
        self.assertIn("[git] base", self.push("a"))

    def test_git_dirs_are_resolved(self):
        self.write("real/.git/worktrees/wt/HEAD", "ref: refs/heads/feature\n")
        self.write("real/.git/worktrees/wt/commondir", "../..\n")
        (self.tmp / "link").symlink_to(self.tmp / "real", target_is_directory=True)
        self.write(".git", "gitdir: link/.git/worktrees/wt\n")
        real = (self.tmp / "real/.git").resolve()
        self.assertEqual(hooks._git_dirs(self.tmp), (real / "worktrees/wt", real))

    def test_symlinked_gitdir(self):
        self.write("elsewhere/real.git/HEAD", "ref: refs/heads/feature\n")
        self.write("elsewhere/real.git/refs/heads/master", SHA + "\n")
        (self.tmp / ".git").symlink_to(self.tmp / "elsewhere/real.git", target_is_directory=True)
        self.assertEqual(self.base_branch(), "master")
        self.assertIsNotNone(self.push("master"))
        self.assertIsNone(self.push("feature"))

    def test_current_branch_last(self):
        self.write(".git/HEAD", "ref: refs/heads/trunk\n")
        self.write(".git/packed-refs", f"{SHA} refs/heads/other\n")
        self.assertEqual(self.base_branch(), "trunk")
        self.assertIsNotNone(self.push("trunk"))
        self.write(".git/HEAD", SHA + "\n")  # detached: git says main, as config.base_branch does
        self.assertEqual(self.base_branch(), "main")

    def test_unreadable_files_fail_closed_for_pushes_only(self):
        broken = {
            ".git": "not a gitdir line\n",
            ".git/HEAD": "garbage\n",
            ".git/refs/remotes/origin/HEAD": "garbage\n",
        }
        for rel, text in broken.items():
            with self.subTest(rel=rel):
                dot_git = self.tmp / ".git"
                if dot_git.is_dir():
                    shutil.rmtree(dot_git)
                elif dot_git.exists():
                    dot_git.unlink()
                if rel != ".git":
                    self.write(".git/HEAD", "ref: refs/heads/feature\n")
                self.write(rel, text)
                why = self.push("a")
                self.assertIn("[git] base", why)
                self.assertIn(FORM, why)
                self.assertEqual(self.decide("git status")[0], "allow")
        shutil.rmtree(self.tmp / ".git", ignore_errors=True)
        self.assertIn("[git] base", self.push("a"))  # no git directory at all

    def test_matches_config_base_branch_on_real_repositories(self):
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        from yanf.config import Config

        def same():
            self.assertEqual(self.base_branch(), Config.load(self.tmp).base_branch)

        _git(self.tmp, "init", "-q", "-b", "trunk", env=env)
        _git(self.tmp, "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty",
             "-m", "x", env=env)
        same()
        _git(self.tmp, "branch", "master", env=env)
        _git(self.tmp, "pack-refs", "--all", env=env)
        self.assertFalse((self.tmp / ".git/refs/heads/master").exists())
        same()
        _git(self.tmp, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/dev", env=env)
        same()
        _git(self.tmp, "worktree", "add", "-q", "-b", "wt", str(self.tmp / "wt"), env=env)
        run, popen = self.no_subprocess()
        with run, popen:
            self.assertEqual(hooks._base_branch(self.tmp / "wt"), "dev")


# Config a case needs so that git would update main: a refmap for a push with no `:dst`.
ORACLE_CONFIG = {
    "git push -u origin yanf/login/T-001": {"remote.origin.push": "refs/heads/yanf/login/T-001:refs/heads/main"},
}
# A porcelain line that updates main or develop (`echo $(…)` joins its fields with spaces).
UPDATE = re.compile(r"\S*:refs/heads/(main|develop)\s+([0-9a-f]+\.\.\.?[0-9a-f]+|\[new branch\]|\[deleted\])")


class OracleTest(unittest.TestCase):
    """For each denied push git can run: git itself would update main or develop."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="yanf-oracle-"))
        cls.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.com",
                   "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.com"}
        for k in [k for k in cls.env if k.startswith("GIT_CONFIG_") and k not in ("GIT_CONFIG_GLOBAL",
                                                                                  "GIT_CONFIG_NOSYSTEM")]:
            del cls.env[k]
        remote, work = cls.tmp / "remote.git", cls.tmp / "work"
        _git(cls.tmp, "init", "-q", "--bare", "-b", "main", str(remote), env=cls.env)
        _git(cls.tmp, "init", "-q", "-b", "main", str(work), env=cls.env)
        _git(work, "commit", "-q", "--allow-empty", "-m", "base", env=cls.env)
        _git(work, "remote", "add", "origin", str(remote), env=cls.env)
        _git(work, "push", "-q", "origin", "main:main", "main:develop", env=cls.env)
        _git(work, "fetch", "-q", "origin", env=cls.env)
        _git(work, "branch", "-q", "-u", "origin/main", "main", env=cls.env)
        _git(work, "commit", "-q", "--allow-empty", "-m", "agent work", env=cls.env)
        _git(work, "branch", "-q", "-f", "develop", "HEAD~1", env=cls.env)  # behind: rebase onto it replays
        for b in ("a", "b", "x", "yanf/login/T-001"):
            _git(work, "branch", "-q", "-f", b, "HEAD", env=cls.env)
        cls.work = work

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_case(self, command):
        clone = self.tmp / f"case-{abs(hash(command))}"
        shutil.copytree(self.work, clone, symlinks=True)
        try:
            env = dict(self.env)
            extra = ORACLE_CONFIG.get(command, {})
            env["GIT_CONFIG_COUNT"] = str(len(extra))
            for i, (k, v) in enumerate(extra.items()):
                env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"] = k, v
            script = re.sub(r"(?<![\w./-])push(?![\w./-])", "push --dry-run --porcelain", command)
            script = script.replace("/tmp", str(clone)).replace("/x", str(clone))
            p = subprocess.run(["bash", "-c", script], cwd=clone, capture_output=True, text=True, env=env,
                               stdin=subprocess.DEVNULL, timeout=30)
            return p.stdout + p.stderr
        finally:
            shutil.rmtree(clone, ignore_errors=True)

    def test_each_denied_push_git_accepts_reaches_a_protected_branch(self):
        self.assertTrue(set(ORACLE_SKIP) <= set(DENIED), set(ORACLE_SKIP) - set(DENIED))
        for command in DENIED:
            if command in ORACLE_SKIP:
                continue
            with self.subTest(command=command):
                out = self.run_case(command)
                self.assertRegex(out, UPDATE, out)


if __name__ == "__main__":
    unittest.main()
