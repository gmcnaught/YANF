"""T-048: the helpers work when the temp directory is reached through a symlink.

macOS's default TMPDIR (/var/folders/…) is a symlink to /private/var/folders/….
git and the engine report resolved paths, so the helpers resolve each temp
directory where they make it. This test makes its own symlink, so it checks
that on every platform.
"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from helpers import ProjectTest, class_template
from test_helpers_templates import INNER, STARTED_TEMPLATE, run_inner


class SymlinkedTempDirTest(unittest.TestCase):
    def symlinked_tempdir(self):
        """Point tempfile at a symlink to a new real dir until the test ends; return (real, link)."""
        real = Path(tempfile.mkdtemp(prefix="yanf-test-real-")).resolve()
        self.addCleanup(shutil.rmtree, real, True)
        link = real.with_name(real.name + "-link")
        os.symlink(real, link, target_is_directory=True)
        self.addCleanup(os.unlink, link)
        self.addCleanup(setattr, tempfile, "tempdir", tempfile.tempdir)
        tempfile.tempdir = str(link)
        return real, link

    def test_project_paths_agree_under_a_symlinked_temp_dir(self):
        real, link = self.symlinked_tempdir()
        self.assertEqual(tempfile.gettempdir(), str(link))
        seen = {}

        class Scratch(ProjectTest):
            init = False

            def setUp(self):
                super().setUp()
                seen["tpl"] = class_template(type(self), STARTED_TEMPLATE)
                self.use_template(seen["tpl"])

            def test_paths(self):
                seen["tmp"] = self.tmp
                task = self.ok("show", "T-001")
                self.assertTrue(task["path"].startswith(str(self.tmp)), (task["path"], str(self.tmp)))
                again = self.ok("start", "T-001")
                self.assertEqual(again["worktree"], str(self.tmp / ".yanf" / "worktrees" / "T-001"))
                self.assertFalse(again["created"])
                seen["ran"] = True

        Scratch.__module__ = INNER
        result = run_inner(Scratch("test_paths"))
        problems = [text for _test, text in result.errors + result.failures]
        self.assertEqual(problems, [], "\n".join(problems))
        self.assertEqual((result.testsRun, result.skipped, seen.get("ran")), (1, [], True))
        # Both dirs were made through the symlink, and the helpers hand out the resolved form.
        self.assertEqual(seen["tmp"].parent, real)
        self.assertEqual(seen["tpl"].parent, real)
        self.assertEqual(list(real.iterdir()), [], "the project, its origin and the template are removed")


if __name__ == "__main__":
    unittest.main()
