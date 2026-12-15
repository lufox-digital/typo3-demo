#!/usr/bin/env python3
"""Tests of scripts/check-seed-tables.py: python3 scripts/test_check_seed_tables.py"""

from __future__ import annotations

import contextlib
import gzip
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("check_seed_tables", SCRIPTS / "check-seed-tables.py")
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)

END = "-- Dump completed on 2026-01-01  0:00:00\n"


def table(name: str, rows: str = "") -> str:
    insert = f"INSERT INTO `{name}` VALUES\n{rows};\n" if rows else ""
    return f"CREATE TABLE `{name}` (\n  `uid` int(11)\n);\nLOCK TABLES `{name}` WRITE;\n{insert}UNLOCK TABLES;\n"


class CheckDumpTest(unittest.TestCase):
    def findings(self, sql: str | bytes, cut: int = 0) -> list[str]:
        data = gzip.compress(sql.encode() if isinstance(sql, str) else sql)
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            path = Path(directory) / "db.sql.gz"
            path.write_bytes(data[: len(data) - cut])
            return check.check_dump(path)

    def test_rows_of_each_listed_table_are_reported(self) -> None:
        for name in sorted(check.EMPTY_TABLES) + ["cache_pages", "cache_pages_tags", "be_sessions", "fe_sessions"]:
            with self.subTest(name):
                findings = self.findings(table("pages", "(1)") + table(name, "(1),\n(2)") + END)
                self.assertEqual(1, len(findings))
                self.assertIn(f"table {name} has rows", findings[0])

    def test_rows_on_the_insert_line_are_reported(self) -> None:
        sql = table("pages", "(1)") + "CREATE TABLE `sys_log` (\n);\nINSERT INTO `sys_log` VALUES (1);\n" + END
        self.assertIn("table sys_log has rows", self.findings(sql)[0])

    def test_empty_listed_tables_and_content_pass(self) -> None:
        content = table("pages", "(1)") + table("tx_nrmcpagent_mcp_server", "(1)") + table("sys_registry", "(1)")
        self.assertEqual([], self.findings(content + table("tx_nrmcpagent_conversation") + table("cache_pages") + END))

    def test_a_table_name_inside_content_passes(self) -> None:
        self.assertEqual([], self.findings(table("pages", "(1,'x\\nINSERT INTO `sys_log` VALUES (1)')") + END))

    def test_a_dump_without_rows_tables_or_end_is_reported(self) -> None:
        for name, sql in {"nothing": "", "no rows": table("pages") + END, "no end": table("pages", "(1)")}.items():
            with self.subTest(name):
                self.assertIn("no complete dump", self.findings(sql)[0])

    def test_a_cut_off_file_is_reported(self) -> None:
        self.assertIn("not readable", self.findings(table("pages", "(1)") + END, cut=12)[0])


class CheckExportScriptTest(unittest.TestCase):
    def setUp(self) -> None:
        self.script = check.EXPORT_SCRIPT.read_text(encoding="utf-8")

    def test_the_lists_agree(self) -> None:
        self.assertEqual([], check.check_export_script(self.script))

    def test_an_entry_dropped_from_the_script_is_reported(self) -> None:
        for entry, name in (("'tx_nrmcpagent_message',", "tx_nrmcpagent_message"), ("cache\\\\_%", "cache_*")):
            with self.subTest(name):
                self.assertEqual(1, self.script.count(entry))
                findings = check.check_export_script(self.script.replace(entry, ""))
                self.assertIn(f"export script: {name} is missing from EXCLUDED_TABLES", findings)

    def test_an_entry_known_only_to_the_script_is_reported(self) -> None:
        findings = check.check_export_script(self.script.replace("'sys_log',", "'sys_log', 'tx_new_log',", 1))
        self.assertEqual(["export script: tx_new_log is missing from scripts/check-seed-tables.py"], findings)

    def test_a_missing_list_is_reported(self) -> None:
        self.assertEqual(["export script: EXCLUDED_TABLES not found"], check.check_export_script("#!/bin/bash\n"))


if __name__ == "__main__":
    unittest.main()
