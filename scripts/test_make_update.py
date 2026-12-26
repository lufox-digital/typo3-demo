#!/usr/bin/env python3
"""Tests of the result of `make update`: python3 scripts/test_make_update.py

A docker stub records every call and fails the ones a test names. The recipe
under test is the one in the Makefile of this checkout.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SETUP = "vendor/bin/typo3 extension:setup"
CHECK = "vendor/bin/typo3 demo:install-tool:check"
STUB = r"""#!/bin/sh
printf '%s\n' "$*" >> "$STUB_LOG"
case "$*" in
  "compose config --services") echo web; exit 0 ;;
  *"exec -T db "*"mariadb -N "*) echo 1; exit 0 ;; # the secret exists
  *"$STUB_FAIL"*) [ -n "$STUB_FAIL" ] && exit "$STUB_CODE" ;;
esac
exit 0
"""


class MakeUpdateTest(unittest.TestCase):
    def update(self, fail: str = "", code: int = 0, stale: str = "") -> tuple[int, str, list[str]]:
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            shutil.copy(ROOT / "Makefile", work)
            (work / "data").symlink_to(ROOT / "data")
            (work / ".env").write_text("TYPO3_DOMAIN=localhost\n")
            (work / ".update-problems").write_text(stale)
            (work / "bin").mkdir()
            stub = work / "bin" / "docker"
            stub.write_text(STUB)
            stub.chmod(0o755)
            log = work / "calls"
            log.touch()
            result = subprocess.run(
                ["make", "update"],
                cwd=work,
                env={
                    "PATH": f"{work / 'bin'}{os.pathsep}{os.environ['PATH']}",
                    "STUB_LOG": str(log),
                    "STUB_FAIL": fail,
                    "STUB_CODE": str(code),
                },
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
            return result.returncode, result.stdout, log.read_text().splitlines()

    def assert_all_steps_ran(self, calls: list[str]) -> None:
        for step in (SETUP, "cache:flush", "cache:warmup", CHECK, "nrllm:agent:status", "image prune"):
            self.assertTrue(any(step in call for call in calls), f"{step} did not run")

    def test_an_update_without_problems_succeeds(self) -> None:
        code, output, calls = self.update(stale="a problem of the previous run\n")
        self.assertEqual(0, code, output)
        self.assertNotIn("::error", output.replace('echo "::error', ""))
        self.assert_all_steps_ran(calls)

    def test_a_failed_extension_setup_fails_the_update_after_the_last_step(self) -> None:
        code, output, calls = self.update(SETUP, 1)
        self.assertNotEqual(0, code)
        self.assertIn("\n::error title=Database update::extension:setup failed", output)
        self.assert_all_steps_ran(calls)

    def test_a_schema_that_is_not_up_to_date_fails_the_update(self) -> None:
        code, output, calls = self.update(CHECK, 3)
        self.assertNotEqual(0, code)
        self.assertIn("\n::error title=Database update::The database schema is not up to date", output)
        self.assert_all_steps_ran(calls)

    def test_a_check_that_did_not_run_fails_the_update(self) -> None:
        # Symfony Console ends with 1 for an uncaught exception and for an unknown command.
        for exit_code in (1, 2):
            with self.subTest(exit_code):
                code, output, calls = self.update(CHECK, exit_code)
                self.assertNotEqual(0, code)
                self.assertIn(
                    f"::The Install Tool check did not run (exit {exit_code}), so the database schema is not verified",
                    output,
                )
                self.assert_all_steps_ran(calls)

    def test_another_unexpected_finding_only_warns(self) -> None:
        code, output, calls = self.update(CHECK, 4)
        self.assertEqual(0, code, output)
        self.assertIn("\n::warning title=Install Tool checks::", output)
        self.assert_all_steps_ran(calls)


if __name__ == "__main__":
    unittest.main()
