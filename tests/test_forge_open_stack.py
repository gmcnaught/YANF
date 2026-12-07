"""T-041: with native stacking, `yanf forge open` puts the task's branch into a gh stack
(`gh stack init` or `gh stack add`), checks the stack against the chain, and guards local refs.

The project is test_forge_open's: A <- B, A `in-pr`, B `in-verify` with a PASS report. `gh` is the
double; `git` is the real one behind the recording double. Every test here ends with
`assert_stack_contract`: only the declared `gh stack` commands ran, `init` and `add` only in a
task's worktree (never the control checkout), and no push was forced.
"""

import json
import os
import shutil
import unittest
from unittest import mock

import doubles
import helpers  # noqa: F401  (every test module imports it: it installs the subprocess guard)
from test_forge_open import GH_PR, PR_A, OpenProject, gh_pr, setup_git, stack_json, submitted
from yanf import forge, lifecycle
from yanf.errors import YanfFail
from yanf.forge import open as forge_open

VIEW = ["stack", "view", "--json"]
NOT_STACKED = {"code": 2, "stderr": "current branch is not part of a stack\n"}
REAL_GIT = f'"${doubles.REAL_GIT_ENV}"'  # in an `sh` side effect: the real git, kept out of the call log


class StackProject(OpenProject):
    def setUp(self):
        super().setUp()
        # calls_with_cwd gives resolved paths (`pwd -P`), so every path compared with it is resolved too.
        self.root = os.path.realpath(self.tmp)
        self.worktrees = os.path.realpath(self.tmp / ".yanf" / "worktrees")
        self.wt_a = os.path.join(self.worktrees, self.A)
        self.wt_b = os.path.join(self.worktrees, self.B)
        self.assertEqual(self.wt_b, os.path.realpath(self.wt))
        self.hosts.script("gh", ["stack", "--help"], stdout="Usage: gh stack\n")
        self.hosts.script("gh", ["extension", "list"], stdout="")
        self.pr_list(1)
        self.hosts.script("gh", ["stack", "submit"], stdout="submitted\n")
        self.hosts.script("gh", ["stack", "view"], NOT_STACKED)  # no branch is in a stack, unless a test says so
        self.hosts.script("gh", ["stack", "init"], stdout="Initialized the stack\n")
        self.hosts.script("gh", ["stack", "add"], stdout="Adopted existing branch\n")
        # T-042: after submit, open reads the pull request's base (B builds on A) and sets its title and body.
        # The template's ancestor A is `in-pr` with no `pr` recorded: its pull request is looked up.
        self.pr_view(self.a_branch)
        self.pr_lookup(self.a_branch, PR_A)
        self.hosts.script("gh", ["pr", "edit"], stdout="")
        self.addCleanup(self.assert_stack_contract)

    # -- scripting

    def pr_list(self, misses, hits=1):
        """The pull request lookup: none for the first `misses` calls, then `hits` times the one submit made."""
        self.hosts.script("gh", ["pr", "list"],
                          [{"stdout": "[]"}] * misses + [{"stdout": json.dumps([gh_pr("OPEN")])}] * hits)

    def view_in(self, cwd, *answers):
        """`gh stack view` in `cwd` answers in turn: a response dict, or the JSON of a stack."""
        self.hosts.script("gh", ["stack", "view"], [a if isinstance(a, dict) else {"stdout": a} for a in answers],
                          cwd=cwd)

    def done_ancestor(self):
        """A is merged and done: B is the bottom of its stack, on main, and so is its pull request."""
        t = self.task(self.A)
        t.meta["status"] = "done"
        t.save()
        self.pr_view("main")

    def bottom_ancestor(self):
        """A third task Z below A (Z <- A <- B), `in-pr`, its branch on origin and with no worktree.
        Returns (ref, branch, its worktree's resolved path)."""
        z = self.ok("new", "task", "login", "Z")["ref"]
        branch = f"yanf/login/{z}-z"
        setup_git("branch", branch, "main", cwd=self.tmp)
        self.bare_fetch("main", branch)
        t = self.task(z)
        t.meta.update(status="in-pr", branch=branch)
        t.save()
        a = self.task(self.A)
        a.meta["depends_on"] = [z]
        a.save()
        self.pr_lookup(branch, PR_Z)  # Z's pull request is on main, and A's on Z's branch
        self.pr_view(branch, PR_A)
        repo = self.repo()
        self.assertEqual([t.ref for t in forge_open._stack_ancestors(repo, repo.get(self.B))], [self.A, z])
        return z, branch, os.path.join(self.worktrees, z)

    # -- reading the call log

    def stack_calls(self):
        """Every `gh stack` call but `--help`, in order, as `(argv, resolved cwd)`."""
        return [(argv, cwd) for argv, cwd in self.hosts.calls_with_cwd("gh")
                if argv[:1] == ["stack"] and argv != ["stack", "--help"]]

    def recorded(self, name):
        """The `gh stack <name>` calls (`init` or `add`), as `(argv, resolved cwd)`."""
        return [(argv, cwd) for argv, cwd in self.stack_calls() if argv[1:2] == [name]]

    def submits(self):
        """The directories `gh stack submit` ran in (matched by prefix, see `submitted`)."""
        return [cwd for argv, cwd in self.stack_calls() if submitted([argv])]

    def assert_not_submitted(self):
        self.assertFalse(submitted(self.hosts.calls("gh")))
        self.assertEqual(self.task(self.B).status, "in-verify")
        self.assertIsNone(self.task(self.B).meta.get("pr"))

    def assert_opened(self, data=None):
        data = data or self.ok("forge", "open", self.B)
        self.assertEqual((data["pr"], data["created"], data["stacking"]), (GH_PR, True, "native"))
        self.assertEqual(self.submits(), [self.wt_b])
        task = self.task(self.B)
        self.assertEqual((task.meta["pr"], task.status), (GH_PR, "in-pr"))
        return data

    def refused(self, error="needs-person"):
        return self.fails("forge", "open", self.B, code=1, error=error)["errors"][0]["message"]

    def assert_stack_contract(self):
        """The epic's contract, for whatever this test ran."""
        for argv, cwd in self.hosts.calls_with_cwd("gh"):
            self.assertNotEqual(argv[:2], ["pr", "merge"], argv)
            if argv[:1] != ["stack"] or argv == ["stack", "--help"] or argv == VIEW:
                continue
            if submitted([argv]):
                self.assertEqual(argv[2:], ["--auto", "--open"], argv)
                continue
            if argv[1:2] == ["init"]:
                self.assertEqual(argv[2:4], ["--base", "main"], argv)
                branches = argv[4:]
            else:
                self.assertEqual(argv[1:2], ["add"], f"`gh {' '.join(argv)}` is not a command YANF may run")
                branches = argv[2:]
                self.assertEqual(len(branches), 1, argv)
            self.assertTrue(branches and not [b for b in branches if b.startswith("-")], argv)
            self.assertNotEqual(cwd, self.root, f"`gh {' '.join(argv)}` ran in the control checkout")
            self.assertEqual(os.path.dirname(cwd), self.worktrees, f"`gh {' '.join(argv)}` ran in {cwd}")
        for push in self.pushes():
            self.assertFalse([a for a in push if a.startswith(("--force", "+")) or a in ("-f", "--mirror", "--all")],
                             push)


class CreateOrExtendTest(StackProject):
    def test_a_bottom_task_inits_its_stack_then_submits(self):
        self.done_ancestor()
        self.view_in(self.wt_b, NOT_STACKED, stack_json("main", self.branch))
        data = self.assert_opened()
        self.assertEqual(data["base"], "main")
        calls = self.stack_calls()
        self.assertEqual(calls[:3], [(VIEW, self.wt_b),
                                     (["stack", "init", "--base", "main", self.branch], self.wt_b),
                                     (VIEW, self.wt_b)])
        self.assertEqual(len(calls), 4, calls)  # the fourth is the submit assert_opened found
        self.assertEqual(self.recorded("add"), [])
        self.assertFalse([c for c in self.hosts.calls("gh") if c[:2] == ["pr", "create"]])

    def test_a_dependent_task_is_added_on_top_of_its_stacked_ancestor(self):
        self.view_in(self.wt_b, NOT_STACKED, stack_json("main", self.a_branch, self.branch))
        self.view_in(self.wt_a, stack_json("main", self.a_branch))
        self.assert_opened()
        self.assertEqual(self.stack_calls()[:4], [(VIEW, self.wt_b), (VIEW, self.wt_a),
                                                  (["stack", "add", self.branch], self.wt_a), (VIEW, self.wt_b)])
        self.assertEqual(self.recorded("init"), [])

    def test_a_dependent_task_with_no_ancestor_stacked_inits_the_whole_chain(self):
        self.view_in(self.wt_b, NOT_STACKED, stack_json("main", self.a_branch, self.branch))
        self.assert_opened()
        self.assertEqual(self.recorded("init"),
                         [(["stack", "init", "--base", "main", self.a_branch, self.branch], self.wt_b)])
        self.assertEqual(self.recorded("add"), [])
        self.assertIn((VIEW, self.wt_a), self.stack_calls())  # the ancestor was asked, in its own worktree

    def test_a_branch_already_in_the_expected_stack_is_only_submitted(self):
        self.view_in(self.wt_b, stack_json("main", self.a_branch, self.branch))
        self.assert_opened()
        self.assertEqual(self.recorded("init") + self.recorded("add"), [])
        self.assertEqual([c for c in self.stack_calls() if c[0] == VIEW], [(VIEW, self.wt_b)])

    def test_a_rerun_after_a_failed_submit_finds_the_stack_and_submits_again(self):
        stack = stack_json("main", self.a_branch, self.branch)
        self.view_in(self.wt_b, NOT_STACKED, stack, stack)
        self.pr_list(2)
        self.hosts.script("gh", ["stack", "submit"], [{"code": 1, "stderr": "GraphQL: something broke\n"},
                                                      {"stdout": "submitted\n"}])
        self.assertIn("something broke", self.refused("host-error"))
        self.assertEqual(self.submits(), [self.wt_b])
        repo = self.repo()  # one load for the three reads: each load runs git, and this test runs two opens
        self.assertEqual(repo.get(self.B).status, "in-verify")
        first = [p[-1] for p in self.pushes()]
        va, vb = (lifecycle.verified_commit(repo, repo.get(ref)) for ref in (self.A, self.B))
        self.assertEqual(sorted(first), sorted([f"{va}:refs/heads/{self.a_branch}", f"{vb}:refs/heads/{self.branch}"]))
        on_origin = (self.remote_sha(self.a_branch), self.remote_sha(self.branch))
        self.assertEqual(on_origin, (va, vb))

        data = self.ok("forge", "open", self.B)
        self.assertEqual((data["pr"], data["created"], data["status"]), (GH_PR, True, "in-pr"))
        self.assertEqual(len(self.recorded("init")), 1)  # the first run's
        self.assertEqual(self.recorded("add"), [])
        self.assertEqual(self.submits(), [self.wt_b, self.wt_b])
        again = [p[-1] for p in self.pushes()][len(first):]
        self.assertTrue(again)
        self.assertLessEqual(set(again), set(first))  # the same verified shas: nothing new
        self.assertEqual((self.remote_sha(self.a_branch), self.remote_sha(self.branch)), on_origin)

    def test_three_tasks_none_stacked_init_names_the_chain_bottom_first(self):
        z, z_branch, wt_z = self.bottom_ancestor()
        self.assertFalse(os.path.exists(wt_z))
        self.view_in(self.wt_b, NOT_STACKED, stack_json("main", z_branch, self.a_branch, self.branch))
        self.assert_opened()
        self.assertEqual(self.recorded("init"),
                         [(["stack", "init", "--base", "main", z_branch, self.a_branch, self.branch], self.wt_b)])
        views = [cwd for argv, cwd in self.stack_calls() if argv == VIEW]
        self.assertEqual(views, [self.wt_b, self.wt_a, wt_z, self.wt_b])  # each ancestor in its own worktree
        self.assertEqual(setup_git("branch", "--show-current", cwd=wt_z).strip(), z_branch)  # recreated for it

    def test_add_needs_the_ancestors_own_chain_below_it(self):
        z, z_branch, wt_z = self.bottom_ancestor()
        self.view_in(self.wt_a, stack_json("main", self.a_branch))  # A is stacked without Z below it
        msg = self.refused()
        for part in (f"main <- {self.a_branch}", f"main <- {z_branch} <- {self.a_branch}", z_branch):
            self.assertIn(part, msg)
        self.assertEqual(self.recorded("init") + self.recorded("add"), [])
        self.assertIn((VIEW, self.wt_a), self.stack_calls())
        self.assert_not_submitted()

    def test_add_on_an_ancestor_with_its_own_chain_below_it(self):
        z, z_branch, wt_z = self.bottom_ancestor()
        self.view_in(self.wt_b, NOT_STACKED, stack_json("main", z_branch, self.a_branch, self.branch))
        self.view_in(self.wt_a, stack_json("main", z_branch, self.a_branch))
        self.assert_opened()
        self.assertEqual(self.recorded("add"), [(["stack", "add", self.branch], self.wt_a)])
        self.assertEqual(self.recorded("init"), [])


class RefusedStackTest(StackProject):
    def assert_nothing_recorded(self):
        self.assertEqual(self.recorded("init") + self.recorded("add"), [])
        self.assert_not_submitted()

    def test_in_a_stack_that_doesnt_list_the_branch(self):
        self.view_in(self.wt_b, stack_json("main", self.a_branch))
        msg = self.refused()
        self.assertIn(f"main <- {self.a_branch}", msg)  # the stack found
        self.assertIn(f"main <- {self.a_branch} <- {self.branch}", msg)  # the chain
        self.assertEqual([c for c in self.stack_calls()], [(VIEW, self.wt_b)])
        self.assert_nothing_recorded()

    def test_a_stack_with_an_extra_unmerged_branch_after_init(self):
        found = stack_json("main", "someone/else", self.a_branch, self.branch)
        self.view_in(self.wt_b, NOT_STACKED, found)
        msg = self.refused()
        self.assertIn(f"main <- someone/else <- {self.a_branch} <- {self.branch}", msg)
        self.assertIn(f"main <- {self.a_branch} <- {self.branch}", msg)
        self.assertEqual(len(self.recorded("init")), 1)  # it ran, in B's worktree; the check came after
        self.assertEqual(self.recorded("init")[0][1], self.wt_b)
        self.assert_not_submitted()
        self.assertEqual(self.remote_sha(self.branch), self.verified(self.B))  # only the verified commit went out

    def test_a_stack_on_another_trunk_after_init(self):
        self.view_in(self.wt_b, NOT_STACKED, stack_json("develop", self.a_branch, self.branch))
        msg = self.refused()
        self.assertIn(f"develop <- {self.a_branch} <- {self.branch}", msg)
        self.assertIn(f"main <- {self.a_branch} <- {self.branch}", msg)
        self.assertEqual([cwd for _, cwd in self.recorded("init")], [self.wt_b])
        self.assert_not_submitted()

    def test_a_stack_with_the_task_under_its_ancestor_after_add(self):
        self.view_in(self.wt_a, stack_json("main", self.a_branch))
        self.view_in(self.wt_b, NOT_STACKED, stack_json("main", self.branch, self.a_branch))
        msg = self.refused()
        self.assertIn(f"main <- {self.branch} <- {self.a_branch}", msg)
        self.assertIn(f"main <- {self.a_branch} <- {self.branch}", msg)
        self.assertEqual([cwd for _, cwd in self.recorded("add")], [self.wt_a])
        self.assert_not_submitted()

    def test_a_stack_with_the_ancestors_out_of_order_after_init(self):
        z, z_branch, wt_z = self.bottom_ancestor()
        self.view_in(self.wt_b, NOT_STACKED, stack_json("main", self.a_branch, z_branch, self.branch))
        msg = self.refused()
        self.assertIn(f"main <- {self.a_branch} <- {z_branch} <- {self.branch}", msg)  # found
        self.assertIn(f"main <- {z_branch} <- {self.a_branch} <- {self.branch}", msg)  # the chain
        self.assertEqual([cwd for _, cwd in self.recorded("init")], [self.wt_b])
        self.assert_not_submitted()

    def test_a_merged_branch_below_that_isnt_in_the_chain_is_accepted(self):
        self.view_in(self.wt_b, stack_json("main", {"name": "yanf/login/old", "isMerged": True}, self.a_branch,
                                           self.branch))
        self.assert_opened()

    def assert_counts_as_unmerged(self, **fields):
        """An entry under the chain that isn't in it, with `isMerged` as given: refused, as unmerged."""
        entry = {"name": "yanf/login/old", **fields}
        self.view_in(self.wt_b, stack_json("main", entry, self.a_branch, self.branch))
        self.assertIn(f"main <- yanf/login/old <- {self.a_branch} <- {self.branch}", self.refused())
        self.assertEqual(self.stack_calls(), [(VIEW, self.wt_b)])
        self.assert_nothing_recorded()

    def test_is_merged_missing_counts_as_unmerged(self):
        self.assert_counts_as_unmerged()

    def test_is_merged_null_counts_as_unmerged(self):
        self.assert_counts_as_unmerged(isMerged=None)

    def test_is_merged_as_a_string_counts_as_unmerged(self):
        self.assert_counts_as_unmerged(isMerged="true")

    def test_a_done_tasks_branch_listed_as_unmerged_is_a_stale_record(self):
        self.done_ancestor()
        self.view_in(self.wt_b, stack_json("main", self.a_branch, self.branch))
        msg = self.refused()
        for part in (self.a_branch, self.A, "stale"):
            self.assertIn(part, msg)
        self.assertEqual(self.stack_calls(), [(VIEW, self.wt_b)])
        self.assert_nothing_recorded()

    def test_a_stale_record_under_the_ancestor_stops_the_add(self):
        z, z_branch, wt_z = self.bottom_ancestor()
        t = self.task(z)
        t.meta["status"] = "done"  # merged and restacked: A is on main now, the record still lists Z
        t.save()
        self.view_in(self.wt_a, stack_json("main", z_branch, self.a_branch))
        msg = self.refused()
        for part in (z_branch, z, "stale"):
            self.assertIn(part, msg)
        self.assertIn((VIEW, self.wt_a), self.stack_calls())
        self.assert_nothing_recorded()

    def test_one_ancestor_stacked_and_another_not(self):
        z, z_branch, wt_z = self.bottom_ancestor()
        self.view_in(wt_z, stack_json("main", z_branch))
        msg = self.refused()
        for part in (f"main <- {z_branch}", f"main <- {z_branch} <- {self.a_branch} <- {self.branch}", self.A, z):
            self.assertIn(part, msg)
        views = [cwd for argv, cwd in self.stack_calls() if argv == VIEW]
        self.assertEqual(views, [self.wt_b, self.wt_a, wt_z])
        self.assert_nothing_recorded()

    def test_the_nearest_ancestor_isnt_the_top_of_its_stack(self):
        self.view_in(self.wt_a, stack_json("main", self.a_branch, "someone/else"))
        msg = self.refused()
        self.assertIn(f"main <- {self.a_branch} <- someone/else", msg)
        self.assertIn(f"main <- {self.a_branch} <- {self.branch}", msg)
        self.assertIn((VIEW, self.wt_a), self.stack_calls())
        self.assert_nothing_recorded()

    def test_the_ancestors_stack_has_another_trunk(self):
        self.view_in(self.wt_a, stack_json("develop", self.a_branch))
        self.assertIn(f"develop <- {self.a_branch}", self.refused())
        self.assertIn((VIEW, self.wt_a), self.stack_calls())
        self.assert_nothing_recorded()

    def test_init_said_ok_and_the_branch_is_still_in_no_stack(self):
        self.assertIn("no stack", self.refused())  # every view exits 2, also the one after init
        self.assertEqual(len(self.recorded("init")), 1)
        self.assert_not_submitted()


class ExitCodeTest(StackProject):
    def test_view_exiting_other_than_0_or_2_is_a_host_error(self):
        self.view_in(self.wt_b, {"code": 4, "stderr": "GitHub API error\n"})
        msg = self.refused("host-error")
        self.assertIn("exited 4", msg)
        self.assertIn("GitHub API error", msg)
        self.assertEqual(self.stack_calls(), [(VIEW, self.wt_b)])
        self.assert_not_submitted()

    def test_an_ancestors_view_exiting_other_than_0_or_2_is_a_host_error(self):
        self.view_in(self.wt_a, {"code": 1, "stderr": "could not read the stack file\n"})
        msg = self.refused("host-error")
        self.assertIn("exited 1", msg)
        self.assertIn(self.A, msg)
        self.assertEqual(self.stack_calls(), [(VIEW, self.wt_b), (VIEW, self.wt_a)])
        self.assert_not_submitted()

    def test_init_exit_8_is_a_host_error_saying_to_rerun(self):
        self.hosts.script("gh", ["stack", "init"], code=8, stderr="stack file is locked\n")
        msg = self.refused("host-error")
        for part in ("exited 8", "locked", f"yanf forge open {self.B}"):
            self.assertIn(part, msg)
        self.assertEqual([cwd for _, cwd in self.recorded("init")], [self.wt_b])
        self.assert_not_submitted()

    def test_add_exit_5_needs_a_person_with_the_exit_code(self):
        self.view_in(self.wt_a, stack_json("main", self.a_branch))
        self.hosts.script("gh", ["stack", "add"], code=5, stderr="branch is already part of a stack\n")
        msg = self.refused("needs-person")
        self.assertIn("exited 5", msg)
        self.assertIn("already part of a stack", msg)
        self.assertEqual([cwd for _, cwd in self.recorded("add")], [self.wt_a])
        self.assert_not_submitted()

    def test_add_exit_8_and_init_exit_5(self):
        self.view_in(self.wt_a, stack_json("main", self.a_branch), NOT_STACKED)
        self.pr_list(2)
        self.hosts.script("gh", ["stack", "add"], code=8, stderr="stack file is locked\n")
        self.assertIn("exited 8", self.refused("host-error"))
        self.hosts.script("gh", ["stack", "init"], code=5, stderr="invalid arguments\n")
        self.assertIn("exited 5", self.refused("needs-person"))
        self.assertEqual((len(self.recorded("add")), len(self.recorded("init"))), (1, 1))
        self.assert_not_submitted()

    def test_view_output_that_isnt_a_stack_is_a_host_error(self):
        self.view_in(self.wt_b, "Usage: gh stack view\n")
        self.assertIn("JSON", self.refused("host-error"))
        self.assertEqual(self.recorded("init") + self.recorded("add"), [])
        self.assert_not_submitted()


class LocalRefGuardTest(StackProject):
    """The real git, and a fake `gh stack` whose side effect changes the local repository."""

    def test_an_add_that_resets_a_local_branch(self):
        old, new = self.local_sha(self.a_branch), self.local_sha("main")
        self.assertNotEqual(old, new)
        self.view_in(self.wt_a, stack_json("main", self.a_branch))
        self.hosts.script("gh", ["stack", "add"], {
            "sh": f"{REAL_GIT} update-ref refs/heads/{self.a_branch} {new}", "stdout": "Adopted existing branch\n"})
        msg = self.refused()
        self.assertEqual(self.local_sha(self.a_branch), new)  # the side effect did happen
        self.assertEqual(self.recorded("add"), [(["stack", "add", self.branch], self.wt_a)])
        for part in (self.a_branch, old, new, "another task", f"yanf forge open {self.B}", "safe"):
            self.assertIn(part, msg)
        self.assert_not_submitted()
        self.assertEqual(self.remote_sha(self.a_branch), old)  # origin keeps what YANF pushed

    def test_an_init_that_switches_a_worktree(self):
        self.done_ancestor()
        self.hosts.script("gh", ["stack", "init"], {"sh": f"{REAL_GIT} switch -q -c elsewhere", "stdout": "ok\n"})
        msg = self.refused()
        self.assertEqual(setup_git("branch", "--show-current", cwd=self.wt).strip(), "elsewhere")  # it did switch
        self.assertEqual([cwd for _, cwd in self.recorded("init")], [self.wt_b])
        self.assertTrue(str(self.wt) in msg or self.wt_b in msg, msg)
        for part in (self.branch, "elsewhere", "switched"):
            self.assertIn(part, msg)
        self.assert_not_submitted()

    def test_a_local_change_wins_when_the_add_raises(self):
        # hostcli.run raises `auth` for this output instead of returning an exit code.
        old, new = self.local_sha(self.a_branch), self.local_sha("main")
        self.view_in(self.wt_a, stack_json("main", self.a_branch))
        self.hosts.script("gh", ["stack", "add"], {
            "sh": f"{REAL_GIT} update-ref refs/heads/{self.a_branch} {new}", "code": 1,
            "stderr": "HTTP 401: Bad credentials\n"})
        msg = self.refused("needs-person")
        self.assertEqual(self.local_sha(self.a_branch), new)  # the side effect did happen
        self.assertEqual(self.recorded("add"), [(["stack", "add", self.branch], self.wt_a)])
        for part in (self.a_branch, old, new):
            self.assertIn(part, msg)
        self.assert_not_submitted()

    def test_an_add_that_raises_and_changes_nothing_keeps_its_code(self):
        self.view_in(self.wt_a, stack_json("main", self.a_branch))
        self.hosts.script("gh", ["stack", "add"], code=1, stderr="HTTP 401: Bad credentials\n")
        self.refused("auth")
        self.assertEqual([cwd for _, cwd in self.recorded("add")], [self.wt_a])
        self.assert_not_submitted()

    def test_an_init_that_moves_a_detached_head(self):
        self.done_ancestor()
        setup_git("checkout", "-q", "--detach", cwd=self.wt_a)  # A's worktree: detached before and after
        old, new = self.local_sha(self.a_branch), self.local_sha("main")
        self.hosts.script("gh", ["stack", "init"], {
            "sh": f"{REAL_GIT} -C '{self.wt_a}' checkout -q --detach {new}", "stdout": "ok\n"})
        msg = self.refused()
        self.assertEqual(setup_git("rev-parse", "HEAD", cwd=self.wt_a).strip(), new)  # it did move
        self.assertEqual(setup_git("branch", "--show-current", cwd=self.wt_a).strip(), "")
        self.assertEqual([cwd for _, cwd in self.recorded("init")], [self.wt_b])
        for part in (old, new, "detached"):
            self.assertIn(part, msg)
        self.assert_not_submitted()

    def test_an_init_that_changes_nothing_passes_the_guard(self):
        self.done_ancestor()
        self.view_in(self.wt_b, NOT_STACKED, stack_json("main", self.branch))
        self.hosts.script("gh", ["stack", "init"], {"sh": f"{REAL_GIT} rev-parse HEAD", "stdout": "ok\n"})
        self.assert_opened()
        self.assertEqual([cwd for _, cwd in self.recorded("init")], [self.wt_b])

    def test_local_state_reads_every_branch_and_worktree(self):
        repo = self.repo()
        branches, worktrees = forge_open._local_state(repo.config.root, self.B)
        self.assertEqual(branches, {b: self.local_sha(b) for b in ("main", self.a_branch, self.branch)})
        by_path = {os.path.realpath(p): b for p, b in worktrees.items()}
        self.assertEqual(by_path, {self.root: "main", self.wt_a: self.a_branch, self.wt_b: self.branch})
        setup_git("checkout", "-q", "--detach", cwd=self.wt)
        _, worktrees = forge_open._local_state(repo.config.root, self.B)
        detached = {os.path.realpath(p): b for p, b in worktrees.items()}[self.wt_b]
        self.assertEqual(detached, f"a detached HEAD at {self.local_sha(self.branch)}")  # so a move is seen

    def test_local_changes_names_what_moved(self):
        before = ({"a": "1" * 40, "b": "2" * 40, "gone": "3" * 40}, {"/w/a": "a", "/w/b": "b", "/w/c": "a"})
        after = ({"a": "1" * 40, "b": "4" * 40, "new": "5" * 40}, {"/w/a": "a", "/w/b": None, "/w/d": "new"})
        self.assertEqual(forge_open._local_changes(before, before), [])
        text = "; ".join(forge_open._local_changes(before, after))
        for part in (f"b moved from {'2' * 40} to {'4' * 40}", "gone", "3" * 40, "new", "5" * 40, "/w/b", "/w/c",
                     "/w/d"):
            self.assertIn(part, text)
        self.assertNotIn("/w/a", text)


class WorktreeTest(StackProject):
    def test_the_tasks_missing_worktree_is_recreated_for_init(self):
        self.done_ancestor()
        setup_git("worktree", "remove", str(self.wt), cwd=self.tmp)
        self.assertFalse(self.wt.exists())
        self.view_in(self.wt_b, NOT_STACKED, stack_json("main", self.branch))
        self.assert_opened()
        self.assertEqual(setup_git("branch", "--show-current", cwd=self.wt).strip(), self.branch)
        self.assertEqual(self.recorded("init"), [(["stack", "init", "--base", "main", self.branch], self.wt_b)])

    def test_an_ancestors_missing_worktree_is_recreated_for_view_and_add(self):
        setup_git("worktree", "remove", self.wt_a, cwd=self.tmp)
        self.assertFalse(os.path.exists(self.wt_a))
        self.view_in(self.wt_b, NOT_STACKED, stack_json("main", self.a_branch, self.branch))
        self.view_in(self.wt_a, stack_json("main", self.a_branch))
        self.assert_opened()
        self.assertEqual(setup_git("branch", "--show-current", cwd=self.wt_a).strip(), self.a_branch)
        self.assertEqual(self.recorded("add"), [(["stack", "add", self.branch], self.wt_a)])

    def test_a_branch_checked_out_in_the_control_checkout_needs_a_person(self):
        setup_git("worktree", "remove", str(self.wt), cwd=self.tmp)
        setup_git("checkout", "-q", self.branch, cwd=self.tmp)
        msg = self.refused()
        self.assertEqual(setup_git("branch", "--show-current", cwd=self.tmp).strip(), self.branch)
        self.assertIn(self.branch, msg)
        self.assertIn("worktree", msg)
        self.assertFalse(self.wt.exists())
        self.assertEqual(self.stack_calls(), [])  # not even a view: there is no worktree to run it in
        self.assert_not_submitted()

    def test_a_worktree_on_another_branch_needs_a_person(self):
        setup_git("switch", "-q", "-c", "elsewhere", cwd=self.wt)
        msg = self.refused()
        self.assertIn("elsewhere", msg)
        self.assertEqual(self.stack_calls(), [])
        self.assert_not_submitted()

    def test_a_directory_git_doesnt_list_as_a_worktree_needs_a_person(self):
        # A plain directory at the worktree's path would run `gh stack` in the control checkout's repository.
        with mock.patch.object(forge_open, "_worktrees", return_value={str(self.tmp): (self.branch, None)}):
            msg = self.refused()
        self.assertIn("doesn't list a worktree", msg)
        self.assertEqual(self.stack_calls(), [])
        self.assert_not_submitted()

    # -- review of 8c07eef: what git resolves in the directory, not only what `git worktree list` says

    def in_worktree(self, owner):
        """`_in_worktree` for `owner`'s worktree, as `forge open B` calls it. For the cases an open can't
        reach in this project: step 2 (`dirty`) or the ancestor checks refuse first."""
        repo = self.repo()
        return forge_open._in_worktree(repo, forge.get_driver(repo.config), repo.get(self.B), repo.get(owner))

    def assert_no_worktree(self, owner, *parts):
        with self.assertRaises(YanfFail) as cm:
            self.in_worktree(owner)
        self.assertEqual(cm.exception.code, "needs-person")
        for part in parts:
            self.assertIn(part, cm.exception.message)
        self.assertEqual(self.stack_calls(), [])

    def stacked_ancestor(self):
        """A is the top of `main <- A`, so an open that got past A's worktree would run `add` there."""
        self.view_in(self.wt_a, stack_json("main", self.a_branch))

    def assert_ancestor_worktree_refused(self, *parts):
        msg = self.refused()
        for part in (self.A, *parts):
            self.assertIn(part, msg)
        self.assertEqual(self.stack_calls(), [(VIEW, self.wt_b)])  # B's view ran; nothing ran for A
        self.assertEqual(self.recorded("init") + self.recorded("add"), [])
        self.assert_not_submitted()

    def test_a_worktree_whose_git_file_is_gone_needs_a_person(self):
        # git still lists it (prunable) on its branch, and git run inside it finds the control checkout.
        self.stacked_ancestor()
        os.unlink(os.path.join(self.wt_a, ".git"))
        listing = setup_git("worktree", "list", "--porcelain", cwd=self.tmp)
        self.assertIn(f"branch refs/heads/{self.a_branch}", listing)
        top = setup_git("rev-parse", "--show-toplevel", cwd=self.wt_a).strip()
        self.assertEqual(os.path.realpath(top), self.root)  # the hazard: `gh stack` there acts on the root
        self.assert_ancestor_worktree_refused("finds the control checkout")

    def test_the_tasks_own_worktree_whose_git_file_is_gone_needs_a_person(self):
        os.unlink(os.path.join(self.wt_b, ".git"))
        self.assertEqual(os.path.realpath(setup_git("rev-parse", "--show-toplevel", cwd=self.wt).strip()), self.root)
        self.assert_no_worktree(self.B, "finds the control checkout")

    def test_a_worktree_path_that_is_the_control_checkout_needs_a_person(self):
        # A symlink to the control checkout, which is on the task's branch: git lists the resolved path
        # (the root) on the right branch, and git inside it resolves to that same path.
        setup_git("worktree", "remove", str(self.wt), cwd=self.tmp)
        setup_git("checkout", "-q", self.branch, cwd=self.tmp)
        os.symlink(self.tmp, self.wt)
        self.assertEqual(os.path.realpath(self.wt), self.root)
        self.assertEqual(setup_git("branch", "--show-current", cwd=self.wt).strip(), self.branch)
        self.assert_no_worktree(self.B, "is the control checkout")

    def test_a_missing_worktree_whose_branch_doesnt_exist_isnt_created(self):
        setup_git("worktree", "remove", self.wt_a, cwd=self.tmp)
        setup_git("branch", "-D", self.a_branch, cwd=self.tmp)
        with mock.patch.object(forge_open.worktree, "create") as create:
            self.assert_no_worktree(self.A, "doesn't exist locally")
        create.assert_not_called()
        self.assertFalse(os.path.exists(self.wt_a))
        self.assertNotIn(self.a_branch, setup_git("branch", "--list", cwd=self.tmp))  # not made from the base

    def test_a_listed_worktree_whose_directory_is_gone_needs_a_person(self):
        self.stacked_ancestor()
        shutil.rmtree(self.wt_a)
        self.assertIn(f"branch refs/heads/{self.a_branch}", setup_git("worktree", "list", "--porcelain", cwd=self.tmp))
        self.assert_ancestor_worktree_refused("directory is gone")
        self.assertFalse(os.path.exists(self.wt_a))

    def test_a_worktree_on_a_detached_head_needs_a_person(self):
        self.stacked_ancestor()
        setup_git("checkout", "-q", "--detach", cwd=self.wt_a)
        self.assertEqual(setup_git("branch", "--show-current", cwd=self.wt_a).strip(), "")
        self.assert_ancestor_worktree_refused("detached HEAD")

    def test_an_ancestors_worktree_on_another_branch_needs_a_person(self):
        setup_git("switch", "-q", "-c", "elsewhere", cwd=self.wt_a)
        msg = self.refused()
        self.assertIn("elsewhere", msg)
        self.assertIn(self.A, msg)
        self.assertEqual(self.stack_calls(), [(VIEW, self.wt_b)])
        self.assert_not_submitted()


class RemoteRefTest(StackProject):
    def stray(self, code):
        """A fake `gh stack init` that creates a branch on origin, then exits `code`."""
        sha = self.local_sha("main")
        self.hosts.script("gh", ["stack", "init"], {
            "sh": f"{REAL_GIT} --git-dir '{self.bare}' update-ref refs/heads/yanf/login/stray {sha}",
            "stdout": "ok\n", "code": code})
        return sha

    def test_a_remote_ref_moved_by_init_is_found_after_submit(self):
        sha = self.stray(0)  # the snapshot is taken before init, so submit's comparison sees it
        self.view_in(self.wt_b, NOT_STACKED, stack_json("main", self.a_branch, self.branch))
        msg = self.refused()
        self.assertEqual(self.remote_sha("yanf/login/stray"), sha)
        self.assertIn("origin refs/heads/yanf/login/stray", msg)
        self.assertEqual(self.submits(), [self.wt_b])
        self.assertIsNone(self.task(self.B).meta.get("pr"))
        self.assertEqual(self.task(self.B).status, "in-verify")

    def test_a_remote_ref_moved_by_an_init_that_fails_wins_over_its_error(self):
        sha = self.stray(5)
        msg = self.refused()
        self.assertEqual(self.remote_sha("yanf/login/stray"), sha)
        self.assertIn("origin refs/heads/yanf/login/stray", msg)
        self.assertEqual([cwd for _, cwd in self.recorded("init")], [self.wt_b])
        self.assert_not_submitted()

    def test_a_refused_stack_also_compares_the_remote_refs(self):
        self.view_in(self.wt_b, stack_json("main", self.a_branch))
        self.refused()
        lists = [i for i, c in enumerate(self.all_calls()) if c[:3] == ["git", "ls-remote", "--heads"]]
        view = next(i for i, c in enumerate(self.all_calls()) if c == ["gh", *VIEW])
        self.assertTrue([i for i in lists if i < view])  # the snapshot, before the stack is read
        self.assertTrue([i for i in lists if i > view])  # the comparison, after the refusal
        self.assert_not_submitted()


PR_Z = "https://github.com/acme/app/pull/10"  # a bottom ancestor's pull request
NOT_ENABLED = {"code": 9, "stderr": "stacked pull requests are not enabled for this repository\n"}


class SubmitTest(StackProject):
    """T-042: what follows `gh stack submit`. Exit 9 falls back to a chained `gh pr create`; every stack
    pull request's base is read back; the task's own pull request gets its title and body; then `pr` is
    recorded. The branch is already in the expected stack (main <- A <- B) unless a test says otherwise."""

    def setUp(self):
        super().setUp()
        self.hosts.script("gh", ["stack", "view"], stdout=stack_json("main", self.a_branch, self.branch),
                          cwd=self.wt_b)

    def ancestor_pr(self, base="main"):
        """A's pull request is recorded on A, and targets `base`."""
        t = self.task(self.A)
        t.meta["pr"] = PR_A
        t.save()
        self.pr_view(base, PR_A)

    def packet(self):
        return self.ok("packet", self.B)["markdown"]

    def note(self):
        return lifecycle.open_note_path(self.task(self.B))

    def assert_not_recorded(self):
        task = self.task(self.B)
        self.assertEqual((task.meta.get("pr"), task.status), (None, "in-verify"))

    def assert_recorded(self):
        task = self.task(self.B)
        self.assertEqual((task.meta.get("pr"), task.status), (GH_PR, "in-pr"))

    def assert_edited(self, bodies, times=1, calls=None):
        """YANF edited a pull request `times` times (`gh pr edit` ran `calls` times: hostcli's retries of
        one edit are several), each on the task's own pull request with its title and the packet body in
        the file."""
        edits = self.pr_calls("edit")
        self.assertEqual(len(edits), times if calls is None else calls, edits)
        for argv in edits:
            self.assertEqual(argv[:5], ["pr", "edit", GH_PR, f"--title={self.B}: B", "--body-file"])
            self.assertEqual(len(argv), 6, argv)
        self.assertEqual(bodies, [self.packet()] * times)

    # -- exit 9: stacked pull requests aren't enabled

    def test_submit_exit_9_creates_a_chained_pull_request(self):
        self.hosts.script("gh", ["stack", "submit"], NOT_ENABLED)
        self.hosts.script("gh", ["pr", "list"], stdout="[]")
        self.hosts.script("gh", ["pr", "create"], stdout=f"Creating pull request\n{GH_PR}\n")
        bodies = self.capture_body()
        data = self.ok("forge", "open", self.B)
        self.assertEqual((data["pr"], data["created"], data["status"], data["stacking"], data["truncated"]),
                         (GH_PR, True, "in-pr", "native", False))
        self.assertIn("aren't enabled", data["note"])
        self.assertIn("chained", data["note"])
        self.assertEqual(self.submits(), [self.wt_b])
        creates = self.pr_calls("create")
        self.assertEqual(len(creates), 1, creates)
        self.assertEqual(creates[0][:7], ["pr", "create", "--base", self.a_branch, "--head", self.branch,
                                          f"--title={self.B}: B"])
        self.assertEqual(bodies, [self.packet()])
        self.assertEqual(self.pr_calls("edit"), [])  # the create just set the title and body
        self.assertEqual([c[2] for c in self.pr_calls("view")], [PR_A, GH_PR])  # the bases, read back
        self.assert_recorded()
        self.assertFalse(self.note().exists())

    def test_submit_exit_9_with_the_pull_request_already_open_edits_and_records_it(self):
        self.hosts.script("gh", ["stack", "submit"], NOT_ENABLED)  # it opened the pull request, then failed
        self.hosts.script("gh", ["pr", "create"], stdout=f"{GH_PR}\n")  # so a create that ran would show
        bodies = self.capture_body("edit")
        data = self.ok("forge", "open", self.B)
        self.assertEqual((data["pr"], data["created"]), (GH_PR, True))
        self.assertIn("aren't enabled", data["note"])
        self.assertEqual(self.pr_calls("create"), [])
        self.assert_edited(bodies)
        self.assert_recorded()

    def test_submit_exit_9_reads_every_base_before_recording(self):
        self.ancestor_pr("yanf/login/old")
        self.hosts.script("gh", ["stack", "submit"], NOT_ENABLED)
        self.hosts.script("gh", ["pr", "list"], stdout="[]")
        self.hosts.script("gh", ["pr", "create"], stdout=f"{GH_PR}\n")
        msg = self.refused()
        for part in (PR_A, "yanf/login/old", "main"):
            self.assertIn(part, msg)
        self.assertEqual(len(self.pr_calls("create")), 1)  # the pull request exists before the bases are read
        self.assertIn(["pr", "view", PR_A], [c[:3] for c in self.pr_calls("view")])
        self.assertEqual(self.pr_calls("edit"), [])
        self.assert_not_recorded()

    # -- the title and body

    def test_a_native_open_sets_the_title_and_body_of_its_own_pull_request_only(self):
        self.ancestor_pr()
        bodies = self.capture_body("edit")
        data = self.assert_opened()
        self.assertEqual((data["truncated"], data["note"]), (False, None))
        self.assert_edited(bodies)
        self.assertEqual(self.pr_calls("create"), [])
        seq = self.hosts.calls("gh")
        submit_at = next(i for i, c in enumerate(seq) if submitted([c]))
        views = [i for i, c in enumerate(seq) if c[:2] == ["pr", "view"]]
        edit_at = next(i for i, c in enumerate(seq) if c[:2] == ["pr", "edit"])
        self.assertEqual(sorted(seq[i][2] for i in views), sorted([PR_A, GH_PR]))  # the ancestor's and its own
        self.assertTrue(all(submit_at < i < edit_at for i in views), (submit_at, views, edit_at))

    def test_a_long_body_is_cut_with_a_note(self):
        long = "\n".join(f"line {i} " + "x" * 90 for i in range(800))
        t = self.task(self.B)
        t.body = t.body.replace("Build it.", long, 1)
        t.save()
        full = self.packet()
        self.assertGreater(len(full), forge_open.BODY_LIMIT)
        bodies = self.capture_body("edit")
        data = self.ok("forge", "open", self.B)
        self.assertIs(data["truncated"], True)
        (body,) = bodies
        self.assertLessEqual(len(body), forge_open.BODY_LIMIT)
        self.assertIn(f"`yanf packet {self.B}`", body)
        self.assertTrue(full.startswith(body[:body.index("\n\n---\n")] + "\n"), "cut on a line boundary")
        self.assert_recorded()

    def edit_fails_then_the_rerun_edits_and_records(self, error, failure, attempts=1):
        """The edit fails with `error`; nothing is recorded. The rerun doesn't submit: it reads the base,
        edits, and records. Returns whether the first run left an open note."""
        self.pr_list(1, hits=2)
        self.hosts.script("gh", ["pr", "edit"], [failure] * attempts + [{"stdout": ""}])
        bodies = self.capture_body("edit")
        self.refused(error)
        self.assert_not_recorded()
        self.assertEqual(self.submits(), [self.wt_b])
        self.assertEqual(len(self.pr_calls("edit")), attempts)
        noted = self.note().exists()

        data = self.ok("forge", "open", self.B)
        self.assertEqual((data["pr"], data["created"], data["reused"], data["status"]), (GH_PR, False, True, "in-pr"))
        self.assertEqual(self.submits(), [self.wt_b])  # the first run's: the rerun ran none
        self.assert_edited(bodies, times=2, calls=attempts + 1)
        self.assertEqual([c[2] for c in self.pr_calls("view")], [PR_A, GH_PR] * 2)  # the bases, read in each run
        self.assert_recorded()
        self.assertFalse(self.note().exists())
        return noted

    def test_an_edit_that_fails_is_a_host_error_and_the_rerun_edits_then_records(self):
        noted = self.edit_fails_then_the_rerun_edits_and_records(
            "host-error", {"code": 1, "stderr": "GraphQL: something broke\n"})
        self.assertTrue(noted)

    def test_an_edit_that_fails_with_auth_keeps_its_code_and_leaves_no_note(self):
        noted = self.edit_fails_then_the_rerun_edits_and_records(
            "auth", {"code": 1, "stderr": "HTTP 401: Bad credentials\n"})
        self.assertFalse(noted)

    def test_an_edit_that_fails_unreachable_keeps_its_code_and_leaves_no_note(self):
        noted = self.edit_fails_then_the_rerun_edits_and_records(
            "unreachable", {"code": 1, "stderr": "Could not resolve host: api.github.com\n"})
        self.assertFalse(noted)

    def test_an_edit_that_is_rate_limited_keeps_its_code_and_leaves_no_note(self):
        noted = self.edit_fails_then_the_rerun_edits_and_records(
            "rate-limited", {"code": 1, "stderr": "HTTP 429\n"}, attempts=4)  # hostcli tries four times
        self.assertFalse(noted)

    # -- bases

    def test_an_ancestors_pull_request_on_another_base_needs_a_person(self):
        self.ancestor_pr("yanf/login/old")  # e.g. submit retargeted it to a merged task's branch
        msg = self.refused()
        for part in (PR_A, self.A, "yanf/login/old", "main"):
            self.assertIn(part, msg)
        self.assertEqual(self.submits(), [self.wt_b])
        self.assertIn(["pr", "view", PR_A], [c[:3] for c in self.pr_calls("view")])
        self.assertEqual(self.pr_calls("edit") + self.pr_calls("create"), [])
        self.assert_not_recorded()
        self.assertTrue(self.note().exists())

    def test_the_tasks_own_pull_request_on_another_base_needs_a_person(self):
        self.ancestor_pr()
        self.pr_view("main")  # B builds on A, and its pull request targets main
        msg = self.refused()
        for part in (GH_PR, "main", self.a_branch):
            self.assertIn(part, msg)
        self.assertEqual(self.submits(), [self.wt_b])
        self.assertEqual(sorted(c[2] for c in self.pr_calls("view")), sorted([PR_A, GH_PR]))
        self.assertEqual(self.pr_calls("edit") + self.pr_calls("create"), [])
        self.assert_not_recorded()

    def test_a_native_rerun_checks_the_bases_before_it_edits_or_records(self):
        self.pr_list(0, hits=2)  # the task's own pull request is open from the start
        self.pr_view("main")
        msg = self.refused()
        for part in (GH_PR, "main", self.a_branch):
            self.assertIn(part, msg)
        self.assertEqual(self.submits(), [])
        self.assertEqual(self.stack_calls(), [])  # no `gh stack` command at all
        self.assertEqual(self.pr_calls("edit") + self.pr_calls("create"), [])
        self.assert_not_recorded()

        self.ancestor_pr("yanf/login/old")  # the ancestor's is read on a rerun too
        self.pr_view(self.a_branch)
        self.assertIn(PR_A, self.refused())
        self.assertEqual(self.submits(), [])
        self.assertEqual(self.pr_calls("edit"), [])
        self.assert_not_recorded()

    # -- an `in-pr` ancestor with no `pr` recorded (the template's A): its pull request is looked up

    def assert_refused_before_any_edit(self, *parts):
        msg = self.refused()
        for part in parts:
            self.assertIn(part, msg)
        self.assertEqual(self.pr_calls("edit"), [])
        self.assert_not_recorded()
        self.assertEqual(json.loads(self.note().read_text(encoding="utf-8"))["code"], "needs-person")
        return msg

    def test_an_ancestor_without_a_recorded_pull_request_is_looked_up_and_its_base_read(self):
        self.assertIsNone(self.task(self.A).meta.get("pr"))
        self.assert_opened()
        self.assertEqual(len(self.lookups(self.a_branch)), 1)
        self.assertEqual([c[2] for c in self.pr_calls("view")], [PR_A, GH_PR])
        self.assertEqual(len(self.pr_calls("edit")), 1)
        self.assertIsNone(self.task(self.A).meta.get("pr"))  # read, never written to the ancestor's task

    def test_a_looked_up_ancestor_pull_request_on_another_base_needs_a_person(self):
        self.pr_view("yanf/login/old", PR_A)
        self.assert_refused_before_any_edit(PR_A, self.A, "yanf/login/old", "main")
        self.assertEqual(self.submits(), [self.wt_b])
        self.assertIsNone(self.task(self.A).meta.get("pr"))

    def test_an_ancestor_with_no_pull_request_after_submit_needs_a_person(self):
        self.pr_lookup(self.a_branch)  # none: submit opens one for every stack branch, so one is missing
        self.assert_refused_before_any_edit(self.A, self.a_branch)
        self.assertEqual(self.submits(), [self.wt_b])
        self.assertEqual(len(self.lookups(self.a_branch)), 1)
        self.assertEqual(self.pr_calls("view"), [])  # the ancestor comes first: nothing was read after it

    def test_an_ancestor_with_no_pull_request_on_a_native_rerun_needs_a_person(self):
        self.pr_list(0)  # the task's own pull request is open from the start
        self.pr_lookup(self.a_branch)
        self.assert_refused_before_any_edit(self.A, self.a_branch)
        self.assertEqual(self.submits(), [])

    def test_submit_exit_9_leaves_an_ancestor_with_no_pull_request_alone_as_the_chained_path_does(self):
        # The decision for the fallback: gh stack opened nothing, and chained stacking opens a pull
        # request on an `in-pr` ancestor's branch without asking whether that ancestor has one.
        self.pr_lookup(self.a_branch)
        self.hosts.script("gh", ["stack", "submit"], NOT_ENABLED)
        self.hosts.script("gh", ["pr", "list"], stdout="[]")
        self.hosts.script("gh", ["pr", "create"], stdout=f"{GH_PR}\n")
        data = self.ok("forge", "open", self.B)
        self.assertEqual((data["pr"], data["created"], data["base"]), (GH_PR, True, self.a_branch))
        self.assertEqual(len(self.lookups(self.a_branch)), 1)
        self.assertEqual([c[2] for c in self.pr_calls("view")], [GH_PR])  # its own base is still read
        self.assert_recorded()

    def test_an_ancestor_whose_recorded_pr_isnt_a_pull_request_url_needs_a_person(self):
        t = self.task(self.A)
        t.meta["pr"] = "https://example.com/not/a/pull-request"
        t.save()
        self.assert_refused_before_any_edit(self.A, "https://example.com/not/a/pull-request", "isn't a pull request URL")
        self.assertEqual(self.lookups(self.a_branch), [])  # a recorded `pr` is never replaced by a lookup
        self.assertEqual(self.pr_calls("view"), [])

    def test_a_pull_request_that_isnt_open_after_submit_needs_a_person(self):
        self.hosts.script("gh", ["pr", "list"], [{"stdout": "[]"}, {"stdout": json.dumps([gh_pr("CLOSED")])}])
        self.assert_refused_before_any_edit(GH_PR, "closed")
        self.assertEqual(self.submits(), [self.wt_b])
        self.assertEqual(self.pr_calls("view") + self.pr_calls("create"), [])

    # -- any other exit

    def submit_exits(self, *codes):
        """Each of `codes` from submit is a `host-error` naming it; nothing is created, edited or recorded.
        (Exit 1 is test_forge_open's test_submit_that_fails_cleanly_reports_its_error.)"""
        self.hosts.script("gh", ["pr", "list"], stdout="[]")
        self.hosts.script("gh", ["pr", "create"], stdout=f"{GH_PR}\n")  # so a create that ran would show
        self.hosts.script("gh", ["stack", "submit"], [{"code": code, "stderr": f"gh stack said {code}\n"}
                                                      for code in codes])
        for code in codes:
            with self.subTest(code=code):
                msg = self.refused("host-error")
                self.assertIn(f"exited {code}", msg)
                self.assertIn(f"gh stack said {code}", msg)
        self.assertEqual(self.submits(), [self.wt_b] * len(codes))
        self.assertEqual(self.pr_calls("create") + self.pr_calls("edit") + self.pr_calls("view"), [])
        self.assert_not_recorded()
        self.assertTrue(self.note().exists())

    def test_submit_exiting_2_or_4_is_a_host_error(self):
        self.submit_exits(2, 4)

    def test_submit_exiting_5_or_8_is_a_host_error(self):
        self.submit_exits(5, 8)


class StackCheckTest(unittest.TestCase):
    """`_stack_problem` and `_parse_view`: the R3 check and the reading of `view --json`, case by case."""

    def problem(self, text, below=("a",), top="b", base="main"):
        return forge_open._stack_problem(forge_open._parse_view(text, "T-002", "gh stack view --json"), base,
                                         list(below), top)

    def test_the_expected_stack_has_no_problem(self):
        self.assertIsNone(self.problem(stack_json("main", "a", "b")))
        self.assertIsNone(self.problem(stack_json("main", "b"), below=()))
        self.assertIsNone(self.problem(stack_json("main", {"name": "m", "isMerged": True}, "a",
                                                  {"name": "n", "isMerged": True}, "b")))
        self.assertIsNone(self.problem(stack_json("main", "a", {"name": "b", "isMerged": True})))

    def test_trunk_top_and_order(self):
        cases = {"another trunk": stack_json("develop", "a", "b"),
                 "trunk not a string": json.dumps({"trunk": {"name": "main"}, "branches": [{"name": "a"},
                                                                                          {"name": "b"}]}),
                 "no trunk": json.dumps({"branches": [{"name": "a"}, {"name": "b"}]}),
                 "not the top": stack_json("main", "a", "b", "c"),
                 "another top on the same chain": stack_json("main", "a", "x"),
                 "below the ancestor": stack_json("main", "b", "a"),
                 "no branches": stack_json("main"),
                 "an ancestor missing": stack_json("main", "b"),
                 "an extra branch": stack_json("main", "x", "a", "b"),
                 "an extra branch above the ancestor": stack_json("main", "a", "x", "b"),
                 "the ancestor merged": stack_json("main", {"name": "a", "isMerged": True}, "b"),
                 "the top listed twice": stack_json("main", "b", "a", "b"),
                 "isMerged missing": stack_json("main", {"name": "x"}, "a", "b"),
                 "isMerged null": stack_json("main", {"name": "x", "isMerged": None}, "a", "b"),
                 "isMerged a string": stack_json("main", {"name": "x", "isMerged": "true"}, "a", "b"),
                 "isMerged 1": stack_json("main", {"name": "x", "isMerged": 1}, "a", "b")}
        for label, text in cases.items():
            with self.subTest(label):
                self.assertIsInstance(self.problem(text), str)
        self.assertIsInstance(self.problem(stack_json("main", "x"), below=()), str)  # a bottom task, another's stack
        self.assertIsInstance(self.problem(stack_json("main", "z", "a", "b"), below=("a", "z")), str)  # out of order
        self.assertIsNone(self.problem(stack_json("main", "z", "a", "b"), below=("z", "a")))

    def test_output_that_isnt_a_stack_is_a_host_error(self):
        for text in ("", "not json", "[]", "null", '"main"', json.dumps({"trunk": "main"}),
                     json.dumps({"trunk": "main", "branches": {"name": "a"}}),
                     json.dumps({"trunk": "main", "branches": ["a"]}),
                     json.dumps({"trunk": "main", "branches": [{"name": "a"}, {"base": "a"}]}),
                     json.dumps({"trunk": "main", "branches": [{"name": 7}]}),
                     json.dumps({"trunk": "main", "branches": [{"name": ""}]})):
            with self.subTest(text=text):
                with self.assertRaises(YanfFail) as cm:
                    forge_open._parse_view(text, "T-002", "gh stack view --json")
                self.assertEqual(cm.exception.code, "host-error")
