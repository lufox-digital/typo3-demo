#!/bin/bash
# Sanitized DB seed export for the PUBLIC repository.
#
# Copies the live database into a scratch schema, strips everything that
# must not be published (API keys, vault secrets, recovery codes, second factors,
# password reset tokens, webhooks, chats, uploads from chats and A2A clients,
# visitor input, logs, sessions, caches, telemetry), and writes the gzipped dump
# to /tmp/typo3-demo-seed.sql.gz.
# Passkey credentials (public-key material only) are intentionally kept so
# a re-seeded instance retains passkey login.
#
# Run on the demo host from the repo root: bash scripts/export-seed-sanitized.sh
set -euo pipefail
cd "$(dirname "$0")/.."

OUT=/tmp/typo3-demo-seed.sql.gz
SCRATCH=seed_export
DB_NAME=$(docker compose exec -T db sh -c 'printf %s "${MARIADB_DATABASE:-typo3}"')

sql() { # sql [mariadb-args...]: run SQL from stdin as root against the db container
    docker compose exec -T db sh -c \
        'MYSQL_PWD="$MARIADB_ROOT_PASSWORD" mariadb -u root "$@"' sh "$@"
}

dump() { # dump <database>: mariadb-dump a database to stdout
    docker compose exec -T db sh -c \
        'MYSQL_PWD="$MARIADB_ROOT_PASSWORD" mariadb-dump -u root --single-transaction --quick --skip-lock-tables "$@"' sh "$@"
}

echo "Cloning live database '$DB_NAME' into scratch schema '$SCRATCH'..."
echo "DROP DATABASE IF EXISTS $SCRATCH; CREATE DATABASE $SCRATCH;" | sql
dump "$DB_NAME" | sql "$SCRATCH"

echo "Sanitizing..."
echo "UPDATE tx_nrllm_provider SET api_key = '';" | sql "$SCRATCH"

# Volatile and sensitive tables: publish structure, never content. A table that
# an installation lacks is skipped. Two groups are easy to miss: nr_mcp_agent
# keeps the chat transcripts in tx_nrmcpagent_message (since 0.15, before that
# in the conversation row), and visitors fill the registration, question and
# review tables. scripts/check-seed-tables.py holds the same list on its own and
# fails in CI if the two differ or if data/db.sql.gz has rows of a listed table.
EXCLUDED_TABLES="SELECT table_name FROM information_schema.tables
      WHERE table_schema='$SCRATCH'
        AND (table_name LIKE 'cache\\_%'
          OR table_name LIKE '%\\_sessions'
          OR table_name IN (
            'sys_log', 'sys_history', 'sys_lockedrecords',
            'sys_messenger_messages', 'sys_http_report',
            'sys_webhook', 'sys_reaction',
            'index_stat_word',
            'tx_nrvault_secret', 'tx_nrvault_secret_begroups_mm',
            'tx_nrvault_secret_writegroups_mm', 'tx_nrvault_audit_log',
            'tx_nrllm_service_usage', 'tx_nrllm_telemetry',
            'tx_nrllm_skill_audit', 'tx_nrllm_eval_result',
            'tx_nrllm_agentrun', 'tx_nrllm_agentrun_event',
            'tx_nrllm_ai_session', 'tx_nrllm_ai_session_message',
            'tx_nrllm_tool_state', 'tx_nrllm_tool_group_state',
            'tx_nrllm_tool_audit', 'tx_nrllm_governance_event',
            'tx_nrllm_call_outcome', 'tx_nrllm_mcp_oauth_grant',
            'tx_nrllm_a2a_send', 'tx_nrllm_a2a_task',
            'tx_nrllm_a2a_event', 'tx_nrllm_a2a_write',
            'tx_nrllm_a2a_dedup', 'tx_nrllm_a2a_file',
            'tx_nrllm_a2a_push_config', 'tx_nrllm_a2a_push_outbox',
            'tx_nrllm_a2a_push_registration', 'tx_nrllm_a2a_push_inbox',
            'tx_nrmcpagent_conversation', 'tx_nrmcpagent_message',
            'tx_nrmcpagent_run_state', 'tx_nrmcpagent_open_point',
            'tx_mcpserver_access_tokens', 'tx_mcpserver_oauth_clients',
            'tx_mcpserver_oauth_codes',
            'tx_nraisearch_unanswered', 'tx_nraisearch_webhook_outbox',
            'tx_nraisearch_webhook_failure',
            'tx_nrlandingpage_workspace_draft', 'tx_nrlandingpage_workspace_link',
            'tx_nrlandingpage_workspace_session',
            'tx_nrlandingpage_workspace_comment',
            'tx_nrlandingpage_workspace_audit',
            'tx_nrrepurpose_domain_model_job', 'tx_nrrepurpose_domain_model_artifact',
            'tx_nrpasskeysbe_consumed_token', 'tx_nrpasskeysbe_rate_limit',
            'tx_nrpasskeysfe_consumed_token', 'tx_nrpasskeysfe_recovery_code',
            'tx_nrpasskeysfe_recovery_capacity',
            'tx_sfeventmgt_domain_model_registration',
            'tx_sfeventmgt_domain_model_registration_fieldvalue',
            'tx_sfeventmgt_domain_model_customnotificationlog',
            'tx_aifilemetadata_token_usage', 'tx_autotranslate_log',
            'tx_cowriter_prompt',
            'tx_index_domain_model_log',
            'tx_netresearchdemosite_social_webhook_receipt'
          ));"
TABLES=$(echo "$EXCLUDED_TABLES" | sql -N "$SCRATCH")
for t in $TABLES; do echo "TRUNCATE TABLE \`$t\`;"; done | sql "$SCRATCH"

# Secrets in single columns of tables that are published: the hash of an open
# password reset link, and the second factors of an account with the TOTP secret.
# A column that an installation lacks is skipped. A set value is replaced by the
# default of the column, which is NULL for the blob mfa.
CLEARED_COLUMNS="SELECT CONCAT(table_name, '.', column_name) FROM information_schema.columns
      WHERE table_schema='$SCRATCH'
        AND CONCAT(table_name, '.', column_name) IN (
            'be_users.mfa', 'be_users.password_reset_token',
            'fe_users.felogin_forgotHash', 'fe_users.mfa');"
CLEARED=$(echo "$CLEARED_COLUMNS" | sql -N "$SCRATCH")
for c in $CLEARED; do echo "UPDATE ${c%.*} SET ${c#*.} = DEFAULT WHERE ${c#*.} <> '';"; done | sql "$SCRATCH"

# Files that came in through an upload: attachments of AI Chat messages
# (attachmentFolder of nr_mcp_agent, by default ai-chat) and files that A2A
# clients sent into the storage that docker/web/entrypoint.sh creates. The file
# itself is not in the repository, but its record would publish the name. The
# rows that point to the file go first, while the subqueries still find it. The
# storage and its file mount stay: the entrypoint creates only what is missing.
CHAT_FOLDER="/ai-chat/"
INBOX_STORAGE="A2A inbox"
UPLOADED="(identifier LIKE '$CHAT_FOLDER%'
           OR storage IN (SELECT uid FROM sys_file_storage WHERE name = '$INBOX_STORAGE'))"
FILES="SELECT uid FROM sys_file WHERE $UPLOADED"
METADATA="SELECT uid FROM sys_file_metadata WHERE file IN ($FILES)"
REFERENCES="SELECT uid FROM sys_file_reference WHERE uid_local IN ($FILES)"
echo "DELETE FROM sys_refindex
      WHERE (tablename = 'sys_file' AND recuid IN ($FILES))
         OR (ref_table = 'sys_file' AND ref_uid IN ($FILES))
         OR (tablename = 'sys_file_metadata' AND recuid IN ($METADATA))
         OR (ref_table = 'sys_file_metadata' AND ref_uid IN ($METADATA))
         OR (tablename = 'sys_file_reference' AND recuid IN ($REFERENCES))
         OR (ref_table = 'sys_file_reference' AND ref_uid IN ($REFERENCES));
      DELETE FROM sys_file_reference WHERE uid_local IN ($FILES);
      DELETE FROM sys_file_metadata WHERE file IN ($FILES);
      DELETE FROM sys_file_processedfile WHERE original IN ($FILES);
      DELETE FROM sys_file WHERE $UPLOADED;" | sql "$SCRATCH"

# Workspace records: never publish them.
#
# A record that lives only in a workspace (t3ver_wsid <> 0) has no live
# counterpart, so RootlineUtility cannot resolve it in workspace 0 and answers
# "Broken rootline. Could not resolve page with uid <n>." Every consumer of the
# rootline then fails — including the localization wizard, which is how this was
# found (NEXT-127: page 119, a sysfolder that existed only in the auto-created
# "MCP Workspace"). Publishing or discarding a workspace is an editorial
# decision on the live instance; a seed for a fresh install must carry neither.
echo "Purging workspace records..."
echo "SELECT table_name FROM information_schema.columns
      WHERE table_schema='$SCRATCH' AND column_name='t3ver_wsid';" \
    | sql -N "$SCRATCH" \
    | while read -r t; do echo "DELETE FROM \`$t\` WHERE t3ver_wsid <> 0;"; done \
    | sql "$SCRATCH"
echo "DELETE FROM sys_refindex WHERE workspace <> 0;" | sql "$SCRATCH"
# sys_preview holds workspace preview links keyed by a hash. It has no
# t3ver_wsid column, so the loop above misses it, and its rows would name
# whatever workspace uid a fresh install happens to create next.
# be_users.workspace_id would likewise point at a workspace that no longer
# exists; TYPO3 falls back to live, but the seed should not ship the dangling
# value in the first place.
echo "DELETE FROM sys_preview;
      UPDATE be_users SET workspace_id = 0 WHERE workspace_id <> 0;" | sql "$SCRATCH"
# sys_workspace* only exist with EXT:workspaces installed. Truncating them
# unconditionally makes the export unrunnable on an installation without it.
for t in sys_workspace sys_workspace_stage; do
    if [ "$(echo "SELECT COUNT(*) FROM information_schema.tables
                  WHERE table_schema='$SCRATCH' AND table_name='$t';" | sql -N "$SCRATCH")" != "0" ]; then
        echo "TRUNCATE TABLE \`$t\`;" | sql "$SCRATCH"
    fi
done

echo "Verifying sanitization..."
KEYS=$(echo "SELECT COALESCE(MAX(LENGTH(api_key)), 0) FROM tx_nrllm_provider;" | sql -N "$SCRATCH")
SECRETS=$(echo "SELECT COUNT(*) FROM tx_nrvault_secret;" | sql -N "$SCRATCH")
LOGS=$(echo "SELECT COUNT(*) FROM sys_log;" | sql -N "$SCRATCH")
UPLOADS=$(echo "SELECT COUNT(*) FROM sys_file WHERE $UPLOADED;" | sql -N "$SCRATCH")
COLUMN_VALUES=0
for c in $CLEARED; do
    n=$(echo "SELECT COUNT(*) FROM ${c%.*} WHERE ${c#*.} <> '';" | sql -N "$SCRATCH")
    COLUMN_VALUES=$((COLUMN_VALUES + n))
done
if [ "$KEYS" != "0" ] || [ "$SECRETS" != "0" ] || [ "$LOGS" != "0" ] || [ "$UPLOADS" != "0" ] || [ "$COLUMN_VALUES" != "0" ]; then
    echo "ERROR: sanitization failed (api_key_len=$KEYS vault_rows=$SECRETS sys_log_rows=$LOGS uploads=$UPLOADS secret_columns=$COLUMN_VALUES)" >&2
    exit 1
fi

# Sum the leftovers across every versioned table, not just pages: one
# unpublished content element is enough to break the page it sits on.
WS_TABLES=$(echo "SELECT COUNT(*) FROM information_schema.columns
                  WHERE table_schema='$SCRATCH' AND column_name='t3ver_wsid';" | sql -N "$SCRATCH")
# A gate that inspects nothing passes everything: the loop below re-runs the
# same information_schema query the purge used, so an empty result would make
# both the purge and its verification vacuous. TYPO3 always has pages and
# tt_content, so a plausible floor is cheap insurance.
if [ "$WS_TABLES" -lt 2 ]; then
    echo "ERROR: only $WS_TABLES versioned tables found - the purge inspected nothing." >&2
    exit 1
fi
WS_ROWS=0
for t in $(echo "SELECT table_name FROM information_schema.columns
                 WHERE table_schema='$SCRATCH' AND column_name='t3ver_wsid';" | sql -N "$SCRATCH"); do
    n=$(echo "SELECT COUNT(*) FROM \`$t\` WHERE t3ver_wsid <> 0;" | sql -N "$SCRATCH")
    WS_ROWS=$((WS_ROWS + n))
done
# Everything the purge touched is re-counted, not just the versioned tables.
# sys_workspace is counted separately because it may legitimately not exist;
# a missing table inside the arithmetic below would abort the whole statement.
WORKSPACES=$(echo "SELECT
      (SELECT COUNT(*) FROM sys_refindex WHERE workspace <> 0)
    + (SELECT COUNT(*) FROM sys_preview)
    + (SELECT COUNT(*) FROM be_users WHERE workspace_id <> 0);" | sql -N "$SCRATCH")
if [ "$(echo "SELECT COUNT(*) FROM information_schema.tables
              WHERE table_schema='$SCRATCH' AND table_name='sys_workspace';" | sql -N "$SCRATCH")" != "0" ]; then
    WORKSPACES=$((WORKSPACES + $(echo "SELECT COUNT(*) FROM sys_workspace;" | sql -N "$SCRATCH")))
fi
if [ "$WS_ROWS" != "0" ] || [ "$WORKSPACES" != "0" ]; then
    echo "ERROR: workspace purge failed (versioned_rows=$WS_ROWS workspace_leftovers=$WORKSPACES over $WS_TABLES versioned tables)" >&2
    exit 1
fi

echo "Exporting to $OUT..."
dump "$SCRATCH" | gzip > "$OUT"
echo "DROP DATABASE $SCRATCH;" | sql

# No excluded table, the vault included, may have rows in the dump itself. The
# names go to a variable first: `zcat | grep -q` under pipefail would report a
# match near the start of the dump as no match, because zcat dies of SIGPIPE.
FILLED=$(zcat "$OUT" | LC_ALL=C sed -n 's/^INSERT INTO .\([A-Za-z0-9_]*\).*/\1/p' | sort -u)
[ -n "$FILLED" ] || { echo "ERROR: the dump holds no rows at all" >&2; exit 1; }
for t in $TABLES; do
    if grep -qxF "$t" <<<"$FILLED"; then
        echo "ERROR: rows of the excluded table $t present in dump" >&2
        rm -f "$OUT"
        exit 1
    fi
done
PASSKEYS=$(zcat "$OUT" | grep -c 'INSERT INTO .tx_nrpasskeysbe_credential.' || true)
echo "Done: $(du -h "$OUT" | cut -f1), BE passkey insert statements: $PASSKEYS"
