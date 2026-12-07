"""The recording doubles themselves: the call log, answers by directory and side effects.

Every forge and tracker test reads the doubles' call log (the no-force-push
assertions among them), so the log's format is tested here directly.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import doubles
import helpers  # noqa: F401  (installs the subprocess guard)

AWKWARD = ["two words", "it's", 'say "hi"', "line\nbreak", "-f", "--force", "", "tab\there", "$HOME `x` \\ *", "é"]


def run(cli, *args, cwd=None):
    return subprocess.run([cli, *args], cwd=cwd, capture_output=True, text=True)


class DirsTest(unittest.TestCase):
    """Two temporary directories, as `tempfile` returns them (through a symlink on macOS)."""

    def setUp(self):
        self.hosts = doubles.install(self)
        self.a = self.tmpdir()
        self.b = self.tmpdir()

    def tmpdir(self):
        d = tempfile.mkdtemp(prefix="yanf-doubles-test-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        return d


class CallsWithCwdTest(DirsTest):
    def test_each_call_is_recorded_with_the_directory_it_ran_in(self):
        self.hosts.script("gh", ["stack"], stdout="ok\n")
        run("gh", "stack", "view", "--json", cwd=self.a)
        run("gh", "stack", "add", "x", cwd=self.b)
        run("glab", "auth", "status", cwd=self.b)
        self.assertEqual(self.hosts.calls_with_cwd("gh"),
                         [(["stack", "view", "--json"], os.path.realpath(self.a)),
                          (["stack", "add", "x"], os.path.realpath(self.b))])
        self.assertEqual(self.hosts.calls_with_cwd("glab"), [(["auth", "status"], os.path.realpath(self.b))])

    def test_the_directory_is_resolved_and_absolute(self):
        link = Path(self.tmpdir()) / "link"
        link.symlink_to(self.a)
        run("gh", "auth", "status", cwd=link)
        [(argv, cwd)] = self.hosts.calls_with_cwd("gh")
        self.assertEqual(argv, ["auth", "status"])
        self.assertIsInstance(cwd, str)
        self.assertTrue(os.path.isabs(cwd), cwd)
        self.assertEqual(cwd, os.path.realpath(self.a))
        self.assertNotEqual(cwd, str(link))

    def test_git_calls_are_recorded_with_their_directory_and_still_run_the_real_git(self):
        p = run("git", "init", "-q", cwd=self.a)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue((Path(self.a) / ".git").is_dir())
        self.assertEqual(self.hosts.calls_with_cwd("git"), [(["init", "-q"], os.path.realpath(self.a))])

    def test_calls_and_all_calls_are_unchanged(self):
        self.hosts.script("gh", ["pr"], stdout="pr\n")
        run("gh", "pr", "list", cwd=self.a)
        run("git", "--version", cwd=self.b)
        run("glab", "mr", "list", cwd=self.a)
        run("gh", cwd=self.b)
        self.assertEqual(self.hosts.all_calls(),
                         [["gh", "pr", "list"], ["git", "--version"], ["glab", "mr", "list"], ["gh"]])
        self.assertEqual(self.hosts.calls("gh"), [["pr", "list"], []])
        self.assertEqual(self.hosts.calls("git"), [["--version"]])
        self.assertEqual(self.hosts.calls("glab"), [["mr", "list"]])
        self.assertEqual(self.hosts.calls("nothing"), [])
        self.assertEqual(self.hosts.calls_with_cwd("nothing"), [])


class LogRoundTripTest(DirsTest):
    def test_awkward_arguments_round_trip(self):
        for cli in ("gh", "glab", "git"):
            with self.subTest(cli=cli):
                run(cli, *AWKWARD, cwd=self.a)
                self.assertEqual(self.hosts.calls(cli), [AWKWARD])
                self.assertEqual(self.hosts.calls_with_cwd(cli), [(AWKWARD, os.path.realpath(self.a))])
        self.assertEqual(self.hosts.all_calls(), [[cli, *AWKWARD] for cli in ("gh", "glab", "git")])

    def test_arguments_that_look_like_log_fields_round_trip(self):
        # A count, a path and a program name as arguments must not be read as record fields.
        calls = [["3", "gh", "0"], [os.path.realpath(self.a), "2"], [], ["git", "1", "push", "--force"], ["0"]]
        for argv in calls:
            run("gh", *argv, cwd=self.a)
        self.assertEqual(self.hosts.calls("gh"), calls)
        self.assertEqual(self.hosts.calls_with_cwd("gh"), [(argv, os.path.realpath(self.a)) for argv in calls])
        self.assertEqual(self.hosts.calls("git"), [])

    def test_a_forced_push_is_visible_in_the_log(self):
        # What the pushes() helpers of the forge tests rely on.
        argv = ["push", "--force-with-lease", "origin", "+refs/heads/x:refs/heads/x"]
        self.hosts.script("git", ["push"], stdout="")
        run("git", *argv, cwd=self.a)
        self.assertEqual([c for c in self.hosts.calls("git") if c[:1] == ["push"]], [argv])
        self.assertEqual([c for c in self.hosts.all_calls() if c[:2] == ["git", "push"]], [["git", *argv]])

    def test_a_directory_with_awkward_characters_round_trips(self):
        d = Path(self.a) / "it's a\ndir"
        d.mkdir()
        run("gh", "auth", "status", cwd=d)
        self.assertEqual(self.hosts.calls_with_cwd("gh"), [(["auth", "status"], os.path.realpath(d))])
        self.assertEqual(self.hosts.calls("gh"), [["auth", "status"]])

    def test_a_damaged_log_is_an_error_not_fewer_calls(self):
        run("gh", "auth", "status", cwd=self.a)
        log = self.hosts.dir / doubles.LOG
        for damaged in (log.read_bytes()[:-len(b"status\0")],  # a record cut short
                        b"gh\0" + os.fsencode(self.a) + b"\0not-a-count\0",
                        log.read_bytes() + b"gh\0"):
            with self.subTest(damaged=damaged):
                log.write_bytes(damaged)
                with self.assertRaises(ValueError):
                    self.hosts.all_calls()
                with self.assertRaises(ValueError):
                    self.hosts.calls_with_cwd("gh")


class AnswerByDirectoryTest(DirsTest):
    def test_an_entry_with_cwd_answers_only_calls_from_that_directory(self):
        self.hosts.script("gh", ["stack", "view"], stdout="in a\n", cwd=self.a)
        self.hosts.script("gh", ["stack", "view"], stdout="elsewhere\n")
        self.assertEqual(run("gh", "stack", "view", "--json", cwd=self.a).stdout, "in a\n")
        self.assertEqual(run("gh", "stack", "view", "--json", cwd=self.b).stdout, "elsewhere\n")
        self.assertEqual(run("gh", "stack", "view", "--json", cwd=self.hosts.dir).stdout, "elsewhere\n")
        self.assertEqual(run("gh", "stack", "view", "--json", cwd=self.a).stdout, "in a\n")

    def test_the_order_of_scripting_does_not_matter(self):
        self.hosts.script("gh", ["stack", "view"], stdout="elsewhere\n")
        self.hosts.script("gh", ["stack", "view"], stdout="in a\n", cwd=self.a)
        self.assertEqual(run("gh", "stack", "view", cwd=self.a).stdout, "in a\n")
        self.assertEqual(run("gh", "stack", "view", cwd=self.b).stdout, "elsewhere\n")

    def test_without_a_cwd_less_entry_other_directories_are_unscripted(self):
        self.hosts.script("gh", ["stack", "view"], stdout="in a\n", cwd=self.a)
        self.assertEqual(run("gh", "stack", "view", cwd=self.a).stdout, "in a\n")
        p = run("gh", "stack", "view", cwd=self.b)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (1, "", "unscripted: gh stack view\n"))

    def test_each_directory_gets_its_own_answer(self):
        self.hosts.script("gh", ["stack", "view"], stdout="a\n", cwd=self.a)
        self.hosts.script("gh", ["stack", "view"], stdout="b\n", cwd=self.b)
        self.assertEqual(run("gh", "stack", "view", cwd=self.b).stdout, "b\n")
        self.assertEqual(run("gh", "stack", "view", cwd=self.a).stdout, "a\n")

    def test_a_list_with_cwd_counts_its_calls_separately(self):
        self.hosts.script("gh", ["stack", "view"], [{"stdout": "a1\n"}, {"stdout": "a2\n"}], cwd=self.a)
        self.hosts.script("gh", ["stack", "view"], [{"stdout": "e1\n"}, {"stdout": "e2\n"}])
        view = lambda d: run("gh", "stack", "view", cwd=d)  # noqa: E731
        self.assertEqual(view(self.b).stdout, "e1\n")
        self.assertEqual(view(self.a).stdout, "a1\n")
        self.assertEqual(view(self.a).stdout, "a2\n")
        self.assertEqual(view(self.b).stdout, "e2\n")
        # Each list runs out on its own, and a call from A never falls through to the other entry.
        past = view(self.a)
        self.assertEqual((past.returncode, past.stderr), (1, "unscripted: gh stack view\n"))
        past = view(self.b)
        self.assertEqual((past.returncode, past.stderr), (1, "unscripted: gh stack view\n"))

    def test_a_cwd_given_through_a_symlink_matches_the_resolved_directory(self):
        link = Path(self.tmpdir()) / "link"
        link.symlink_to(self.a)
        self.hosts.script("gh", ["stack", "view"], stdout="linked\n", cwd=link)
        self.hosts.script("gh", ["stack", "add"], stdout="as tempfile gave it\n", cwd=self.a)
        self.assertEqual(run("gh", "stack", "view", cwd=os.path.realpath(self.a)).stdout, "linked\n")
        self.assertEqual(run("gh", "stack", "view", cwd=link).stdout, "linked\n")
        self.assertEqual(run("gh", "stack", "add", cwd=os.path.realpath(self.a)).stdout, "as tempfile gave it\n")
        self.assertEqual(run("gh", "stack", "add", cwd=self.a).stdout, "as tempfile gave it\n")
        self.assertEqual({cwd for _, cwd in self.hosts.calls_with_cwd("gh")}, {os.path.realpath(self.a)})

    def test_cwd_may_be_a_path_object_and_hold_awkward_characters(self):
        d = Path(self.a) / "it's a dir"
        d.mkdir()
        self.hosts.script("gh", ["stack", "view"], stdout="quoted\n", cwd=d)
        self.assertEqual(run("gh", "stack", "view", cwd=d).stdout, "quoted\n")
        self.assertEqual(run("gh", "stack", "view", cwd=self.a).returncode, 1)

    def test_longest_prefix_wins_among_entries_with_cwd_and_among_those_without(self):
        self.hosts.script("gh", ["stack"], stdout="a short\n", cwd=self.a)
        self.hosts.script("gh", ["stack", "view"], stdout="a long\n", cwd=self.a)
        self.hosts.script("gh", ["pr"], stdout="short\n")
        self.hosts.script("gh", ["pr", "view"], stdout="long\n")
        self.assertEqual(run("gh", "stack", "view", cwd=self.a).stdout, "a long\n")
        self.assertEqual(run("gh", "stack", "add", cwd=self.a).stdout, "a short\n")
        self.assertEqual(run("gh", "pr", "view", cwd=self.a).stdout, "long\n")
        self.assertEqual(run("gh", "pr", "list", cwd=self.b).stdout, "short\n")

    def test_a_longer_prefix_without_cwd_wins_over_a_shorter_one_with(self):
        # The prefix decides first; the directory only settles entries for the same prefix.
        self.hosts.script("gh", ["stack"], stdout="a short\n", cwd=self.a)
        self.hosts.script("gh", ["stack", "view"], stdout="long\n")
        self.assertEqual(run("gh", "stack", "view", cwd=self.a).stdout, "long\n")
        self.assertEqual(run("gh", "stack", "add", cwd=self.a).stdout, "a short\n")

    def test_rescripting_replaces_only_the_entry_for_the_same_prefix_and_directory(self):
        self.hosts.script("gh", ["stack", "view"], [{"stdout": "a1\n"}, {"stdout": "a2\n"}], cwd=self.a)
        self.hosts.script("gh", ["stack", "view"], stdout="elsewhere\n")
        self.assertEqual(run("gh", "stack", "view", cwd=self.a).stdout, "a1\n")
        self.hosts.script("gh", ["stack", "view"], stdout="elsewhere again\n")
        self.assertEqual(run("gh", "stack", "view", cwd=self.a).stdout, "a2\n")  # its count went on
        self.assertEqual(run("gh", "stack", "view", cwd=self.b).stdout, "elsewhere again\n")
        self.hosts.script("gh", ["stack", "view"], [{"stdout": "new\n"}], cwd=os.path.realpath(self.a))
        self.assertEqual(run("gh", "stack", "view", cwd=self.a).stdout, "new\n")  # replaced, counted afresh
        self.assertEqual(run("gh", "stack", "view", cwd=self.b).stdout, "elsewhere again\n")

    def test_git_can_be_answered_by_directory_and_passes_through_elsewhere(self):
        self.hosts.script("git", ["--version"], stdout="scripted\n", cwd=self.a)
        self.assertEqual(run("git", "--version", cwd=self.a).stdout, "scripted\n")
        self.assertTrue(run("git", "--version", cwd=self.b).stdout.startswith("git version"))

    def test_the_auth_default_still_answers_everywhere(self):
        self.hosts.script("gh", ["auth", "status"], stderr="not logged in\n", code=1, cwd=self.a)
        self.assertEqual(run("gh", "auth", "status", cwd=self.a).returncode, 1)
        self.assertIn(doubles.SENTINEL, run("gh", "auth", "status", cwd=self.b).stdout)


class ScratchRepoTest(DirsTest):
    """A scratch repository with two commits on `main` and a branch `x` at the first."""

    def setUp(self):
        super().setUp()
        self.repo = self.tmpdir()
        self.git = shutil.which("git", path=os.pathsep.join(os.environ["PATH"].split(os.pathsep)[1:]))
        self.real("init", "-q", "-b", "main")
        self.first = self.commit("one")
        self.real("branch", "x")
        self.second = self.commit("two")

    def real(self, *args):
        """The real git, not the double: nothing here reaches the call log."""
        p = subprocess.run([self.git, "-c", "user.name=T", "-c", "user.email=t@example.invalid",
                            "-c", "commit.gpgsign=false", *args], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def commit(self, message):
        self.real("commit", "-q", "--allow-empty", "-m", message)
        return self.real("rev-parse", "HEAD")


class SideEffectTest(ScratchRepoTest):
    def test_the_real_git_is_exported(self):
        self.assertEqual(os.environ["YANF_TEST_REAL_GIT"], self.git)
        self.assertNotEqual(Path(self.git).parent, self.hosts.bin)

    def test_a_side_effect_moves_a_branch_before_the_response_prints(self):
        self.assertEqual(self.real("rev-parse", "x"), self.first)
        self.hosts.script("gh", ["stack", "add"], {
            "sh": f'"$YANF_TEST_REAL_GIT" update-ref refs/heads/x {self.second}\n'
                  '"$YANF_TEST_REAL_GIT" rev-parse x\n'
                  'pwd -P\n',
            "stdout": "added\n", "stderr": "note\n", "code": 3})
        p = run("gh", "stack", "add", "x", cwd=self.repo)
        self.assertEqual(self.real("rev-parse", "x"), self.second)
        # The snippet ran first (its output comes before the response's), in the call's directory.
        self.assertEqual(p.stdout, f"{self.second}\n{os.path.realpath(self.repo)}\nadded\n")
        self.assertEqual((p.returncode, p.stderr), (3, "note\n"))
        # Through $YANF_TEST_REAL_GIT the side effect stays out of the log.
        self.assertEqual(self.hosts.calls("git"), [])
        self.assertEqual(self.hosts.calls_with_cwd("gh"), [(["stack", "add", "x"], os.path.realpath(self.repo))])

    def test_a_plain_git_in_the_snippet_goes_through_the_double_and_is_recorded(self):
        self.hosts.script("gh", ["stack", "init"], {"sh": "git switch -q x", "stdout": "ok\n"})
        self.assertEqual(self.real("rev-parse", "--abbrev-ref", "HEAD"), "main")
        p = run("gh", "stack", "init", cwd=self.repo)
        self.assertEqual((p.returncode, p.stdout), (0, "ok\n"))
        self.assertEqual(self.real("rev-parse", "--abbrev-ref", "HEAD"), "x")
        self.assertEqual(self.hosts.calls_with_cwd("git"), [(["switch", "-q", "x"], os.path.realpath(self.repo))])
        self.assertEqual(self.hosts.all_calls(), [["gh", "stack", "init"], ["git", "switch", "-q", "x"]])

    def test_side_effects_in_a_list_run_one_per_call(self):
        ref = lambda sha: f'"$YANF_TEST_REAL_GIT" update-ref refs/heads/x {sha}'  # noqa: E731
        self.hosts.script("gh", ["stack", "add"], [{"sh": ref(self.second), "stdout": "1\n"},
                                                    {"stdout": "2\n"},
                                                    {"sh": ref(self.first), "stdout": "3\n"}])
        self.assertEqual(run("gh", "stack", "add", cwd=self.repo).stdout, "1\n")
        self.assertEqual(self.real("rev-parse", "x"), self.second)
        self.assertEqual(run("gh", "stack", "add", cwd=self.repo).stdout, "2\n")
        self.assertEqual(self.real("rev-parse", "x"), self.second)
        self.assertEqual(run("gh", "stack", "add", cwd=self.repo).stdout, "3\n")
        self.assertEqual(self.real("rev-parse", "x"), self.first)

    def test_a_side_effect_with_cwd_runs_only_for_that_directory(self):
        marker = Path(self.a) / "ran"
        self.hosts.script("gh", ["stack", "add"], {"sh": "touch ran", "stdout": "in repo\n"}, cwd=self.repo)
        self.hosts.script("gh", ["stack", "add"], stdout="elsewhere\n")
        self.assertEqual(run("gh", "stack", "add", cwd=self.a).stdout, "elsewhere\n")
        self.assertFalse(marker.exists())
        self.assertEqual(run("gh", "stack", "add", cwd=self.repo).stdout, "in repo\n")
        self.assertTrue((Path(self.repo) / "ran").exists())
        self.assertFalse(marker.exists())

    def test_the_snippet_sees_the_arguments_and_cannot_change_the_response(self):
        self.hosts.script("gh", ["stack", "add"], {
            "sh": "printf '%s|' \"$0\" \"$@\"\nexit 7\necho not reached", "stdout": "\nadded\n", "code": 0})
        p = run("gh", "stack", "add", "it's a branch", cwd=self.a)
        self.assertEqual((p.returncode, p.stdout), (0, "gh|stack|add|it's a branch|\nadded\n"))

    def test_a_snippet_with_quotes_and_several_lines_runs_as_written(self):
        self.hosts.script("gh", ["x"], {"sh": "v='it'\"'\"'s'\nif [ \"$v\" = \"it's\" ]; then\n  echo \"$v\" > out\nfi\n"})
        self.assertEqual(run("gh", "x", cwd=self.a).returncode, 0)
        self.assertEqual((Path(self.a) / "out").read_text(), "it's\n")

    def test_a_scripted_git_can_carry_a_side_effect(self):
        self.hosts.script("git", ["fetch"], {
            "sh": f'"$YANF_TEST_REAL_GIT" update-ref refs/heads/x {self.second}', "stdout": "fetched\n"})
        self.assertEqual(run("git", "fetch", "origin", cwd=self.repo).stdout, "fetched\n")
        self.assertEqual(self.real("rev-parse", "x"), self.second)
        self.assertEqual(self.hosts.calls("git"), [["fetch", "origin"]])


class UnchangedTest(DirsTest):
    def test_the_unscripted_message(self):
        p = run("gh", "pr", "view", "it's", "two words", cwd=self.a)
        self.assertEqual((p.returncode, p.stdout, p.stderr),
                         (1, "", "unscripted: gh pr view 'it'\"'\"'s' 'two words'\n"))
        p = run("glab", cwd=self.a)
        self.assertEqual((p.returncode, p.stderr), (1, "unscripted: glab\n"))

    def test_script_without_cwd_answers_every_directory(self):
        self.hosts.script("gh", ["pr"], [{"stdout": "one\n"}, {"stdout": "two\n", "stderr": "warn\n", "code": 4}])
        self.assertEqual(run("gh", "pr", "list", cwd=self.a).stdout, "one\n")
        p = run("gh", "pr", "list", cwd=self.b)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (4, "two\n", "warn\n"))
        self.hosts.script("gh", ["pr"], stdout="again\n")
        self.assertEqual(run("gh", "pr", "list", cwd=self.b).stdout, "again\n")

    def test_git_passes_through_with_its_output_exit_code_and_directory(self):
        self.assertEqual(run("git", "init", "-q", cwd=self.a).returncode, 0)
        p = run("git", "rev-parse", "--show-toplevel", cwd=self.a)
        self.assertEqual(p.stdout.strip(), os.path.realpath(self.a))
        p = run("git", "rev-parse", "--verify", "-q", "refs/heads/none", cwd=self.a)
        self.assertEqual((p.returncode, p.stdout), (1, ""))
        p = run("git", "rev-parse", "--show-toplevel", cwd=self.b)
        self.assertEqual(p.returncode, 128)

    def test_environment_is_restored_on_cleanup(self):
        before = {k: os.environ.get(k) for k in ("PATH", doubles.ENV, "YANF_TEST_REAL_GIT")}
        d = doubles.Doubles()
        self.assertNotEqual(os.environ["PATH"], before["PATH"])
        d.cleanup()
        self.assertEqual({k: os.environ.get(k) for k in before}, before)

    def test_without_the_git_double_git_is_not_recorded(self):
        self.hosts.cleanup()
        d = doubles.install(self, git=False)
        self.assertFalse((d.bin / "git").exists())
        self.assertTrue(run("git", "--version", cwd=self.a).stdout.startswith("git version"))
        self.assertEqual(d.all_calls(), [])


if __name__ == "__main__":
    unittest.main()
