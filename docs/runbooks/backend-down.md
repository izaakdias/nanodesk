# Runbook: corporate backend down or slow

**Symptoms**: tool spans with `tool.error`, replies saying the system is unavailable,
`backend_unavailable` in traces.

1. Confirm: `curl $NANODESK_BACKEND_URL/healthz` (or the provider's status page).
2. Writes are safe to retry: every write carries an `Idempotency-Key`. Do not replay
   requests by hand without the original key.
3. If the outage is long, set `tools.allowed` in the tenant YAML to read-only tools and
   add an `extra_instructions` line telling customers the system is in maintenance.
   No deploy needed.
4. After recovery, revert the YAML and check `/_stats` (or the real system) for duplicates.
