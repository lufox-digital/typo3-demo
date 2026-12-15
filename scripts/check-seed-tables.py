#!/usr/bin/env python3
"""Fail if the database seed carries rows of a table that must stay empty.

The seed is public, so chats, visitor input, logs, sessions, caches, vault
secrets and access tokens never belong in it. scripts/export-seed-sanitized.sh
empties their tables; `make export-seed` and a dump taken by hand do not. This
check reads the dump that is committed, and it keeps its own copy of the table
list: an entry dropped from the export script is reported instead of passing
unnoticed. Account and API client records are seed content and not checked.

Usage: check-seed-tables.py [dump.sql.gz]   (default: data/db.sql.gz)

Standard library only. Exit status 1 on any finding.
"""

from __future__ import annotations

import fnmatch
import gzip
import re
import sys
import zlib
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
        "tx_aifilemetadata_token_usage",
        "tx_autotranslate_log",
        "tx_cowriter_prompt",
        "tx_index_domain_model_log",
        "tx_mcpserver_access_tokens",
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
        "tx_nrpasskeysbe_rate_limit",
        "tx_nrrepurpose_domain_model_artifact",
        "tx_nrrepurpose_domain_model_job",
        "tx_nrvault_audit_log",
        "tx_nrvault_secret",
        "tx_nrvault_secret_begroups_mm",
        "tx_nrvault_secret_writegroups_mm",
        "tx_sfeventmgt_domain_model_customnotificationlog",
        "tx_sfeventmgt_domain_model_registration",
        "tx_sfeventmgt_domain_model_registration_fieldvalue",
    }
)

INSERT = re.compile(rb"^(?:INSERT|REPLACE)\b[^`]*\bINTO `([^`]+)`")


def must_be_empty(table: str) -> bool:
    return table in EMPTY_TABLES or any(fnmatch.fnmatchcase(table, p) for p in EMPTY_PATTERNS)


def check_dump(path: Path) -> list[str]:
    """Return one message per finding in the gzipped dump."""
    tables = 0
    filled: set[str] = set()
    complete = False
    try:
        with gzip.open(path, "rb") as dump:
            for line in dump:
                if line.startswith(b"CREATE TABLE "):
                    tables += 1
                elif match := INSERT.match(line):
                    filled.add(match.group(1).decode())
                elif line.startswith(b"-- Dump completed"):
                    complete = True
    except (OSError, EOFError, zlib.error) as error:
        return [f"{path}: not readable as a gzipped dump: {error}"]
    # A check that read nothing must not pass: an empty or cut-off dump has no
    # rows of these tables either.
    if not tables or not filled or not complete:
        return [f"{path}: no complete dump ({tables} tables, {len(filled)} with rows, end marker: {complete})"]
    print(f"{path}: {tables} tables, {len(filled)} with rows")
    return [f"{path}: table {name} has rows, but must be empty in the seed" for name in sorted(filled) if must_be_empty(name)]


def check_export_script(text: str) -> list[str]:
    """Return one message per difference between the script's list and this one."""
    query = re.search(r'^EXCLUDED_TABLES="(.*?)"$', text, re.DOTALL | re.MULTILINE)
    if not query:
        return ["export script: EXCLUDED_TABLES not found"]
    patterns = {p.replace("\\\\_", "_").replace("%", "*") for p in re.findall(r"table_name LIKE '([^']+)'", query.group(1))}
    listed = re.search(r"table_name IN \((.*?)\)", query.group(1), re.DOTALL)
    script = patterns | set(re.findall(r"'(\w+)'", listed.group(1) if listed else ""))
    own = EMPTY_PATTERNS | EMPTY_TABLES
    return [f"export script: {name} is missing from EXCLUDED_TABLES" for name in sorted(own - script)] + [
        f"export script: {name} is missing from scripts/check-seed-tables.py" for name in sorted(script - own)
    ]


def main(argv: list[str]) -> int:
    findings = check_dump(Path(argv[1]) if len(argv) > 1 else DUMP)
    findings += check_export_script(EXPORT_SCRIPT.read_text(encoding="utf-8"))
    for finding in findings:
        print(f"ERROR: {finding}")
    print(f"{len(EMPTY_TABLES)} tables and {len(EMPTY_PATTERNS)} name patterns checked, {len(findings)} findings")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
