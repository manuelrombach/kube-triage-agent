# Runbook: HTTP 5xx spike from database connection pool exhaustion

**Symptoms:** 5xx ratio rises on endpoints that touch the database, logs show
`QueuePool limit ... reached` or `connection timed out`, pool in-use equals pool max.

## Remediation
1. Find leaked connections: look for code paths that do not release a connection on error.
2. Check slow queries; long transactions hold connections and starve the pool.
3. Short term: increase the pool size (and the database `max_connections` if needed).
4. Set a pool checkout timeout and a statement timeout so requests fail fast instead of piling up.
