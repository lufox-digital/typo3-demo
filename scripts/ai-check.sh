#!/bin/sh
# Runs one short AI task and says whether the AI of this instance answers:
#   scripts/ai-check.sh [SECONDS TO WAIT, default 300]
#
# The logs of the workflows that call it are public, so it prints the model and
# the seconds, or the class of the error, and never an answer or a message.
#
# The task is queued and the scheduler service runs it, because only the worker
# may read the provider key (worker.technicalBeUserUid); a command may not. So
# the check also shows that the queue moves.
set -eu

limit=${1:-300}

query() {
  sql=$1
  echo "$sql" | docker compose exec -T db sh -c \
    'MYSQL_PWD="$MARIADB_PASSWORD" mariadb -N -u "$MARIADB_USER" "$MARIADB_DATABASE"'
}
# Lines of the TYPO3 log that hold one of the words.
lines_with() {
  words=$1
  docker compose exec -T web sh -c 'cat var/log/typo3_*.log 2>/dev/null' | grep -c -i -E "$words" || true
}
fail() {
  reason=$1
  echo "::error title=AI check::$reason"
  exit 1
}

# A provider answers a used-up credit and too many requests with the same
# status 429. Only the words in its answer tell the two apart.
credit='insufficient_quota|exceeded your current quota'
rate='rate_limit_exceeded|rate limit reached'
credit_before=$(lines_with "$credit")
rate_before=$(lines_with "$rate")
last_call=$(query 'SELECT COALESCE(MAX(uid), 0) FROM tx_nrllm_telemetry;')

output=$(docker compose exec -T -u www-data web vendor/bin/typo3 \
  nrllm:task:enqueue translate-de --input 'Good morning' 2>&1) || fail 'The task could not be queued.'
run=$(printf '%s' "$output" | grep -oE '[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}' | head -n 1)
[ -n "$run" ] || fail 'The task was queued without a run.'

waited=0
while :; do
  status=$(query "SELECT status FROM tx_nrllm_agentrun WHERE uuid = '$run';")
  case "$status" in
    completed | failed | cancelled) break ;;
    *) ;; # queued or running
  esac
  [ "$waited" -lt "$limit" ] || fail "The task is still '$status' after $waited seconds."
  sleep 10
  waited=$((waited + 10))
done

if [ "$status" = completed ]; then
  call=$(query "SELECT CONCAT(IF(served_model = '', model, served_model), ', ', ROUND(latency_ms / 1000, 1), ' seconds') FROM tx_nrllm_telemetry WHERE uid > $last_call AND success = 1 ORDER BY uid LIMIT 1;")
  echo "AI check: worked (${call:-no record of the call})"
  exit 0
fi

class=$(query "SELECT error_class FROM tx_nrllm_agentrun WHERE uuid = '$run';")
case "$class" in
  *CreditExhaustedException)
    fail 'insufficient_quota: the credit of the provider account is used up.'
    ;;
  *RateLimitException)
    if [ "$(lines_with "$credit")" -gt "$credit_before" ]; then
      fail 'insufficient_quota: the credit of the provider account is used up.'
    elif [ "$(lines_with "$rate")" -gt "$rate_before" ]; then
      fail 'rate_limit_exceeded: the provider account sends too many requests.'
    fi
    fail 'The provider refused with status 429; the log does not say whether credit or rate.'
    ;;
  *) ;;
esac
fail "The task ended as '$status': ${class:-no error class}"
