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
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("check_seed_tables", SCRIPTS / "check-seed-tables.py")
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)

END = "-- Dump completed on 2026-01-01  0:00:00\n"


def table(name: str, rows: str = "", columns: str = "uid") -> str:
    insert = f"INSERT INTO `{name}` VALUES\n{rows};\n" if rows else ""
    fields = ",\n".join(f"  `{column}` text" for column in columns.split())
    return f"CREATE TABLE `{name}` (\n{fields}\n);\nLOCK TABLES `{name}` WRITE;\n{insert}UNLOCK TABLES;\n"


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
        content = table("pages", "(1)") + table("be_groups", "(1)") + table("sys_registry", "(1)")
        self.assertEqual([], self.findings(content + table("tx_nrmcpagent_conversation") + table("cache_pages") + END))

    def test_rows_of_an_unlisted_table_named_like_credentials_are_reported(self) -> None:
        for word in ("credential", "oauth", "recovery", "secret", "session", "token"):
            with self.subTest(word):
                findings = self.findings(table("pages", "(1)") + table(f"tx_new_{word}_item", "(1)") + END)
                self.assertEqual(1, len(findings))
                self.assertIn(f"table tx_new_{word}_item has rows and a name like credentials", findings[0])

    def test_an_allowed_or_empty_table_named_like_credentials_passes(self) -> None:
        with mock.patch.dict(check.ALLOWED_TABLES, {"tx_allowed_token": "a reason"}):
            self.assertEqual([], self.findings(table("tx_allowed_token", "(1)") + table("tx_new_token") + END))
        self.assertTrue(all(check.ALLOWED_TABLES.values()), "an allowed table has no reason")

    def test_a_value_in_a_cleared_column_is_reported_without_the_value(self) -> None:
        for name in sorted(check.CLEARED_COLUMNS):
            owner, column = name.split(".")
            with self.subTest(name):
                # The other columns that the check reads in this table stay empty.
                others = [n.split(".")[1] for n in sorted(check.READ_COLUMNS) if n != name and n.startswith(f"{owner}.")]
                empty, null = ",''" * len(others), ",NULL" * len(others)
                rows = (
                    rf"(1,'a\'),(\n,','hidden'{null}),(2,NULL,''{empty}),"
                    rf"(3,'',NULL{null}),(4,'','hidden'{empty}),(5,'','!hidden'{empty})"
                )
                findings = self.findings(table(owner, rows, " ".join(["uid note", column, *others])) + END)
                self.assertEqual(1, len(findings))
                self.assertIn(f"column {name} has a value, but must be empty in the seed (3x)", findings[0])
                self.assertNotIn("hidden", findings[0])

    def test_an_empty_cleared_column_passes(self) -> None:
        for value in ("''", "NULL"):
            with self.subTest(value):
                rows = f"(1,'a',{value},{value},{value}),\n(2,'x\\'),(y',{value},{value},{value})"
                self.assertEqual([], self.findings(table("be_users", rows, "uid note password mfa password_reset_token") + END))

    def test_the_frontend_account_of_the_extension_seed_is_reported(self) -> None:
        rows = "(1,'admin','','',''),\n(2,'demo','','',''),\n(3,'demo2','','','')"
        findings = self.findings(table("fe_users", rows, "uid username password mfa felogin_forgotHash") + END)
        self.assertEqual(1, len(findings))
        self.assertIn("table fe_users has the account demo, which data/seed-extensions.sql must create (1x)", findings[0])

    def test_a_chat_upload_is_reported(self) -> None:
        rows = "(1,1,'/user_upload/a.png'),\n(2,1,'/ai-chat/4/hidden.png')"
        findings = self.findings(table("sys_file", rows, "uid storage identifier") + END)
        self.assertEqual(1, len(findings))
        self.assertIn("table sys_file has a file below /ai-chat/ (1x)", findings[0])

    def test_a_file_of_an_a2a_client_is_reported(self) -> None:
        files = table("sys_file", "(1,1,'/a.png'),\n(2,7,'/hidden.pdf'),\n(3,8,'/hidden.txt')", "uid storage identifier")
        storages = table("sys_file_storage", "(1,'fileadmin'),\n(7,'A2A inbox'),\n(8,'A2A inbox')", "uid name")
        # mariadb-dump writes sys_file first; the order must not matter.
        for sql in (files + storages, storages + files):
            with self.subTest(sql[:30]):
                findings = self.findings(sql + END)
                self.assertEqual(1, len(findings))
                self.assertIn("table sys_file has a file in the storage A2A inbox (2x)", findings[0])

    def test_other_files_and_an_empty_inbox_pass(self) -> None:
        rows = "(1,1,'/user_upload/ai-chat/a.png'),\n(2,1,'/ai-chat.png')"
        storages = table("sys_file_storage", "(1,'fileadmin'),\n(7,'A2A inbox')", "uid name")
        self.assertEqual([], self.findings(table("sys_file", rows, "uid storage identifier") + storages + END))

    def test_rows_that_cannot_be_read_are_reported(self) -> None:
        sql = table("sys_file_storage", "(1,'')", "uid name")
        for name, broken in {
            "too many values": sql.replace("(1,'')", "(1,'','')"),
            "open quote": sql.replace("(1,'')", "(1,'')',')"),
            "text between rows": sql.replace("(1,'')", "(1,''),\n-- (2,'')\n(3,'')"),
            "column list": sql.replace(" VALUES\n", " (`name`, `uid`) VALUES\n"),
        }.items():
            with self.subTest(name):
                self.assertNotEqual(sql, broken)
                self.assertIn("rows that this check cannot read", "".join(self.findings(broken + END)))

    def test_a_missing_column_is_reported(self) -> None:
        self.assertIn("no column name", self.findings(table("sys_file_storage", "(1)") + END)[0])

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

    def test_a_column_or_folder_dropped_from_the_script_is_reported(self) -> None:
        for entry, message in (
            ("'be_users.password_reset_token',", "be_users.password_reset_token is missing from CLEARED_COLUMNS"),
            ("'fe_users.felogin_forgotHash'", "fe_users.felogin_forgotHash is missing from CLEARED_COLUMNS"),
            ("'be_users.password',", "be_users.password is missing from CLEARED_COLUMNS"),
            ("'fe_users.password',", "fe_users.password is missing from CLEARED_COLUMNS"),
            ("'tx_nrllm_a2a_client.token_hash',", "tx_nrllm_a2a_client.token_hash is missing from CLEARED_COLUMNS"),
            ("'tx_nrllm_a2a_client.token_issued',", "tx_nrllm_a2a_client.token_issued is missing from CLEARED_COLUMNS"),
            ("'tx_nrllm_a2a_client.token_prefix',", "tx_nrllm_a2a_client.token_prefix is missing from CLEARED_COLUMNS"),
            ("'tx_nrmcpagent_mcp_server.auth_token'", "tx_nrmcpagent_mcp_server.auth_token is missing from CLEARED_COLUMNS"),
            ("'be_users.mfa', ", "be_users.mfa is missing from CLEARED_COLUMNS"),
            ("'fe_users.mfa'", "fe_users.mfa is missing from CLEARED_COLUMNS"),
            ('SEEDED_FRONTEND_USER="demo"', "SEEDED_FRONTEND_USER is not demo"),
            ('CHAT_FOLDER="/ai-chat/"', "CHAT_FOLDER is not /ai-chat/"),
            ('INBOX_STORAGE="A2A inbox"', "INBOX_STORAGE is not A2A inbox"),
        ):
            with self.subTest(entry):
                self.assertEqual(1, self.script.count(entry))
                self.assertEqual([f"export script: {message}"], check.check_export_script(self.script.replace(entry, "")))

    def test_a_column_known_only_to_the_script_is_reported(self) -> None:
        findings = check.check_export_script(self.script.replace("'be_users.pass", "'be_users.new_token', 'be_users.pass", 1))
        self.assertEqual(["export script: be_users.new_token is missing from scripts/check-seed-tables.py"], findings)

    def test_an_entry_known_only_to_the_script_is_reported(self) -> None:
        findings = check.check_export_script(self.script.replace("'sys_log',", "'sys_log', 'tx_new_log',", 1))
        self.assertEqual(["export script: tx_new_log is missing from scripts/check-seed-tables.py"], findings)

    def test_a_missing_list_is_reported(self) -> None:
        self.assertEqual(["export script: EXCLUDED_TABLES not found"], check.check_export_script("#!/bin/bash\n"))


if __name__ == "__main__":
    unittest.main()
