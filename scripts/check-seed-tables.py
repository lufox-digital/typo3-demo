#!/usr/bin/env python3
"""Fail if the database seed carries data that must not be published.

The seed is public, so login credentials, chats, uploads from chats and A2A
clients, visitor input, logs, sessions, caches, vault secrets, access tokens and
webhooks never belong in it. Accounts are seed content, but without password,
second factor and passkey.
scripts/export-seed-sanitized.sh removes them; `make export-seed` and a dump
taken by hand do not. This check reads the dump that is committed, and it keeps
its own copy of the lists: an entry dropped from the export script is reported
instead of passing unnoticed.

A table that the lists do not name fails the check too if it has rows and its
name sounds like credentials, until ALLOWED_TABLES gives a reason for it.

Usage: check-seed-tables.py [dump.sql.gz]   (default: data/db.sql.gz)

Standard library only. Exit status 1 on any finding.
"""

from __future__ import annotations

import fnmatch
import gzip
import re
import sys
import zlib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DUMP = ROOT / "data" / "db.sql.gz"
EXPORT_SCRIPT = ROOT / "scripts" / "export-seed-sanitized.sh"

EMPTY_PATTERNS = frozenset({"cache_*", "*_sessions"})
EMPTY_TABLES = frozenset(
    {
        "index_stat_word",
        "sys_history",
        "sys_http_report",
        "sys_lockedrecords",
        "sys_log",
        "sys_messenger_messages",
        "sys_reaction",
        "sys_webhook",
        "tx_aifilemetadata_token_usage",
        "tx_autotranslate_log",
        "tx_cowriter_prompt",
        "tx_index_domain_model_log",
        "tx_mcpserver_access_tokens",
        "tx_mcpserver_oauth_clients",
        "tx_mcpserver_oauth_codes",
        "tx_netresearchdemosite_social_webhook_receipt",
        "tx_nraisearch_unanswered",
        "tx_nraisearch_webhook_failure",
        "tx_nraisearch_webhook_outbox",
        "tx_nrlandingpage_workspace_audit",
        "tx_nrlandingpage_workspace_comment",
        "tx_nrlandingpage_workspace_draft",
        "tx_nrlandingpage_workspace_link",
        "tx_nrlandingpage_workspace_session",
        "tx_nrllm_a2a_dedup",
        "tx_nrllm_a2a_event",
        "tx_nrllm_a2a_file",
        "tx_nrllm_a2a_push_config",
        "tx_nrllm_a2a_push_inbox",
        "tx_nrllm_a2a_push_outbox",
        "tx_nrllm_a2a_push_registration",
        "tx_nrllm_a2a_send",
        "tx_nrllm_a2a_task",
        "tx_nrllm_a2a_write",
        "tx_nrllm_agentrun",
        "tx_nrllm_agentrun_event",
        "tx_nrllm_ai_session",
        "tx_nrllm_ai_session_message",
        "tx_nrllm_call_outcome",
        "tx_nrllm_eval_result",
        "tx_nrllm_governance_event",
        "tx_nrllm_mcp_oauth_grant",
        "tx_nrllm_service_usage",
        "tx_nrllm_skill_audit",
        "tx_nrllm_telemetry",
        "tx_nrllm_tool_audit",
        "tx_nrllm_tool_group_state",
        "tx_nrllm_tool_state",
        "tx_nrmcpagent_conversation",
        "tx_nrmcpagent_message",
        "tx_nrmcpagent_open_point",
        "tx_nrmcpagent_run_state",
        "tx_nrpasskeysbe_consumed_token",
        "tx_nrpasskeysbe_credential",
        "tx_nrpasskeysbe_rate_limit",
        "tx_nrpasskeysfe_consumed_token",
        "tx_nrpasskeysfe_credential",
        "tx_nrpasskeysfe_recovery_capacity",
        "tx_nrpasskeysfe_recovery_code",
        "tx_nrrepurpose_domain_model_artifact",
        "tx_nrrepurpose_domain_model_job",
        "tx_nrvault_audit_log",
        "tx_nrvault_secret",
        "tx_nrvault_secret_begroups_mm",
        "tx_nrvault_secret_writegroups_mm",
        "tx_nrvault_workspace_draft",
        "tx_sfeventmgt_domain_model_customnotificationlog",
        "tx_sfeventmgt_domain_model_registration",
        "tx_sfeventmgt_domain_model_registration_fieldvalue",
    }
)

# Columns that must be empty or NULL in tables that are published.
CLEARED_COLUMNS = frozenset(
    {
        "be_users.mfa",
        "be_users.password",
        "be_users.password_reset_token",
        "fe_users.felogin_forgotHash",
        "fe_users.mfa",
        "fe_users.password",
        "tx_nrllm_a2a_client.token_hash",
        "tx_nrllm_a2a_client.token_issued",
        "tx_nrllm_a2a_client.token_prefix",
        "tx_nrmcpagent_mcp_server.auth_token",
    }
)
# data/seed-extensions.sql creates this frontend account with the password that
# the login page shows, but only if the dump does not bring the row.
SEEDED_FRONTEND_USER = "demo"
# No sys_file record below this folder or in the storage of this name: they hold
# the attachments of AI Chat messages and the files that A2A clients sent.
CHAT_FOLDER = "/ai-chat/"
INBOX_STORAGE = "A2A inbox"
READ_COLUMNS = CLEARED_COLUMNS | {
    "fe_users.username",
    "sys_file.identifier",
    "sys_file.storage",
    "sys_file_storage.name",
    "sys_file_storage.uid",
}

# Any other table with one of these words in its name may have rows only if it
# is listed here with the reason.
CREDENTIAL_NAME = re.compile(r"credential|oauth|recovery|secret|session|token", re.IGNORECASE)
ALLOWED_TABLES: dict[str, str] = {}

INSERT = re.compile(rb"^(?:INSERT|REPLACE)\b[^`]*\bINTO `([^`]+)`")
PLAIN_INSERT = re.compile(rb"[A-Z ]+ `[^`]+` VALUES")
COLUMN = re.compile(rb"^  `([^`]+)` ")
# One row of an INSERT, one value of a row. Quoted text can hold any character;
# the dump escapes quotes and line breaks in it with a backslash.
ROW = re.compile(rb"\(((?:[^'()]|'(?:[^'\\]|\\.)*')*)\)[,;]")
VALUE = re.compile(rb"((?:[^',]|'(?:[^'\\]|\\.)*')+)(?:,|\Z)")


def must_be_empty(table: str) -> bool:
    return table in EMPTY_TABLES or any(fnmatch.fnmatchcase(table, p) for p in EMPTY_PATTERNS)


def table_finding(table: str) -> str | None:
    """Say why a table must not have rows, or return None."""
    if must_be_empty(table):
        return f"table {table} has rows, but must be empty in the seed"
    if CREDENTIAL_NAME.search(table) and table not in ALLOWED_TABLES:
        return f"table {table} has rows and a name like credentials: empty it in the export or allow it with a reason"
    return None


def read_rows(table: str, columns: list[str], line: bytes) -> list[dict[str, bytes]]:
    """Return the values of READ_COLUMNS for each row in a line of an INSERT."""
    rows = [VALUE.findall(row) for row in ROW.findall(line)]
    # Text beside the rows other than the plain start of the statement means
    # that a row was not understood. That must not pass as clean.
    rest = ROW.sub(b"", line).strip()
    if (rest and not PLAIN_INSERT.fullmatch(rest)) or any(len(row) != len(columns) for row in rows):
        raise ValueError(f"table {table} has rows that this check cannot read")
    wanted = sorted(name.split(".")[1] for name in READ_COLUMNS if name.split(".")[0] == table)
    for column in wanted:
        if column not in columns:
            raise ValueError(f"table {table} has rows, but no column {column}")
    return [{column: row[columns.index(column)] for column in wanted} for row in rows]


def value_findings(rows: dict[str, list[dict[str, bytes]]]) -> list[str]:
    """Return one message per kind of forbidden value, with the number of rows but without the value."""
    found: Counter[str] = Counter()
    for name in CLEARED_COLUMNS:
        table, column = name.split(".")
        set_rows = [row for row in rows.get(table, []) if row[column] not in (b"''", b"NULL")]
        found[f"column {name} has a value, but must be empty in the seed"] += len(set_rows)
    for row in rows.get("fe_users", []):
        found[f"table fe_users has the account {SEEDED_FRONTEND_USER}, which data/seed-extensions.sql must create"] += (
            row["username"] == f"'{SEEDED_FRONTEND_USER}'".encode()
        )
    inbox = {row["uid"] for row in rows.get("sys_file_storage", []) if row["name"] == f"'{INBOX_STORAGE}'".encode()}
    for row in rows.get("sys_file", []):
        found[f"table sys_file has a file below {CHAT_FOLDER}"] += row["identifier"].startswith(f"'{CHAT_FOLDER}".encode())
        found[f"table sys_file has a file in the storage {INBOX_STORAGE}"] += row["storage"] in inbox
    return [f"{finding} ({count}x)" for finding, count in sorted(found.items()) if count]


def check_dump(path: Path) -> list[str]:
    """Return one message per finding in the gzipped dump."""
    tables = 0
    filled: set[str] = set()
    complete = False
    table = ""
    reading = False
    columns: dict[str, list[str]] = {}
    rows: dict[str, list[dict[str, bytes]]] = {name.split(".")[0]: [] for name in READ_COLUMNS}
    unreadable: set[str] = set()
    try:
        with gzip.open(path, "rb") as dump:
            for line in dump:
                if line.startswith(b"CREATE TABLE "):
                    tables += 1
                    table = line.split(b"`")[1].decode()
                    columns[table] = []
                elif match := COLUMN.match(line):
                    columns.setdefault(table, []).append(match.group(1).decode())
                elif match := INSERT.match(line):
                    table = match.group(1).decode()
                    filled.add(table)
                    reading = table in rows
                elif line.startswith(b"-- Dump completed"):
                    complete = True
                if reading:
                    try:
                        rows[table] += read_rows(table, columns.get(table, []), line)
                    except ValueError as error:
                        unreadable.add(str(error))
                    reading = not line.rstrip().endswith(b";")
    except (OSError, EOFError, zlib.error) as error:
        return [f"{path}: not readable as a gzipped dump: {error}"]
    # A check that read nothing must not pass: an empty or cut-off dump has no
    # rows of these tables either.
    if not tables or not filled or not complete:
        return [f"{path}: no complete dump ({tables} tables, {len(filled)} with rows, end marker: {complete})"]
    print(f"{path}: {tables} tables, {len(filled)} with rows")
    findings = [finding for name in sorted(filled) if (finding := table_finding(name))]
    findings += sorted(unreadable) + value_findings(rows)
    return [f"{path}: {finding}" for finding in findings]


def check_export_script(text: str) -> list[str]:
    """Return one message per difference between the script's lists and these."""
    query = re.search(r'^EXCLUDED_TABLES="(.*?)"$', text, re.DOTALL | re.MULTILINE)
    if not query:
        return ["export script: EXCLUDED_TABLES not found"]
    patterns = {p.replace("\\\\_", "_").replace("%", "*") for p in re.findall(r"table_name LIKE '([^']+)'", query.group(1))}
    listed = re.search(r"table_name IN \((.*?)\)", query.group(1), re.DOTALL)
    script = patterns | set(re.findall(r"'(\w+)'", listed.group(1) if listed else ""))
    own = EMPTY_PATTERNS | EMPTY_TABLES
    findings = [f"export script: {name} is missing from EXCLUDED_TABLES" for name in sorted(own - script)]
    cleared = re.search(r'^CLEARED_COLUMNS="(.*?)"$', text, re.DOTALL | re.MULTILINE)
    columns = set(re.findall(r"'(\w+\.\w+)'", cleared.group(1) if cleared else ""))
    findings += [f"export script: {name} is missing from CLEARED_COLUMNS" for name in sorted(CLEARED_COLUMNS - columns)]
    for variable, value in (
        ("SEEDED_FRONTEND_USER", SEEDED_FRONTEND_USER),
        ("CHAT_FOLDER", CHAT_FOLDER),
        ("INBOX_STORAGE", INBOX_STORAGE),
    ):
        if f'\n{variable}="{value}"\n' not in text:
            findings.append(f"export script: {variable} is not {value}")
    unknown = (script - own) | (columns - CLEARED_COLUMNS)
    return findings + [f"export script: {name} is missing from scripts/check-seed-tables.py" for name in sorted(unknown)]


def main(argv: list[str]) -> int:
    findings = check_dump(Path(argv[1]) if len(argv) > 1 else DUMP)
    findings += check_export_script(EXPORT_SCRIPT.read_text(encoding="utf-8"))
    for finding in findings:
        print(f"ERROR: {finding}")
    checked = f"{len(EMPTY_TABLES)} tables, {len(EMPTY_PATTERNS)} name patterns and {len(READ_COLUMNS)} columns"
    print(f"{checked} checked, {len(findings)} findings")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
