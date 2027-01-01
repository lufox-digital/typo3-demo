#!/usr/bin/env python3
"""Tests of scripts/ai-check.sh: python3 scripts/test_ai_check.py

A docker stub answers the queries from the files of a test directory.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "ai-check.sh"
RUN = "0b5e2f0a-1c2d-4e3f-8a9b-0c1d2e3f4a5b"
SECRET = "a text of the provider"
CREDIT = f"You exceeded your current quota, please check your plan. {SECRET}"
RATE = f"Rate limit reached for gpt in organization. {SECRET}"
STUB = r"""#!/bin/sh
case "$*" in
  *nrllm:task:enqueue*)
    [ -f queue-fails ] && { echo "$ANSWER"; exit 1; }
    [ -z "$LOG_LINE" ] || echo "$LOG_LINE" >> log
    echo "[OK] Queued run $RUN." ;;
  *var/log*) cat log ;;
  *)
    sql=$(cat)
    case "$sql" in
      *MAX*) echo 41 ;;
      *"SELECT status"*) echo "$STATUS" ;;
      *"uid > 41 AND success = 1"*) echo "gpt-x, 1.3 seconds" ;;
      *"SELECT error_class"*) echo "$CLASS" ;;
      *) echo "unexpected query: $sql" >&2; exit 9 ;;
    esac ;;
esac
"""
RATE_LIMIT = r"Netresearch\NrLlm\Provider\Exception\ProviderRateLimitException"
CREDIT_EXHAUSTED = r"Netresearch\NrLlm\Provider\Exception\ProviderCreditExhaustedException"


class AiCheckTest(unittest.TestCase):
    def check(self, status: str, error: str = "", line: str = "", queue_fails: bool = False) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            # Lines of an earlier failure must not decide this one.
            (work / "log").write_text(f"{CREDIT}\n{RATE}\n")
            if queue_fails:
                (work / "queue-fails").touch()
            (work / "bin").mkdir()
            stub = work / "bin" / "docker"
            stub.write_text(STUB)
            stub.chmod(0o755)
            result = subprocess.run(
                ["sh", str(SCRIPT), "0"],
                cwd=work,
                env={
                    "PATH": f"{work / 'bin'}{os.pathsep}{os.environ['PATH']}",
                    "RUN": RUN,
                    "STATUS": status,
                    "CLASS": error,
                    "LOG_LINE": line,
                    "ANSWER": SECRET,
                },
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
            self.assertNotIn(SECRET, result.stdout)
            return result.returncode, result.stdout

    def test_an_answer_names_model_and_seconds(self) -> None:
        self.assertEqual((0, "AI check: worked (gpt-x, 1.3 seconds)\n"), self.check("completed"))

    def test_a_used_up_credit_is_named(self) -> None:
        code, output = self.check("failed", RATE_LIMIT, CREDIT)
        self.assertEqual(1, code)
        self.assertIn("::error title=AI check::insufficient_quota", output)

    def test_the_class_for_used_up_credit_is_enough(self) -> None:
        code, output = self.check("failed", CREDIT_EXHAUSTED)
        self.assertEqual(1, code)
        self.assertIn("::error title=AI check::insufficient_quota", output)

    def test_too_many_requests_are_named(self) -> None:
        code, output = self.check("failed", RATE_LIMIT, RATE)
        self.assertEqual(1, code)
        self.assertIn("::error title=AI check::rate_limit_exceeded", output)

    def test_a_refusal_without_a_word_in_the_log_says_so(self) -> None:
        code, output = self.check("failed", RATE_LIMIT)
        self.assertEqual(1, code)
        self.assertIn("the log does not say whether credit or rate", output)

    def test_another_error_names_its_class(self) -> None:
        code, output = self.check("failed", r"Some\ConnectionException", CREDIT)
        self.assertEqual(1, code)
        self.assertIn(r"The task ended as 'failed': Some\ConnectionException", output)

    def test_a_task_that_no_worker_takes_fails(self) -> None:
        code, output = self.check("queued")
        self.assertEqual(1, code)
        self.assertIn("The task is still 'queued' after 0 seconds.", output)

    def test_a_task_that_cannot_be_queued_fails(self) -> None:
        code, output = self.check("completed", queue_fails=True)
        self.assertEqual(1, code)
        self.assertIn("The task could not be queued.", output)


if __name__ == "__main__":
    unittest.main()
