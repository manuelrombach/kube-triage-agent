# Runbook: CrashLoopBackOff from missing configuration

**Symptoms:** pod in `CrashLoopBackOff`, waiting reason `CrashLoopBackOff`, container exits
quickly with a startup exception such as `KeyError`, `missing required env var` or a failed
secret mount. Memory and CPU look normal.

## Remediation
1. Read the last log lines of the crashed container; the exception names the missing setting.
2. Add the missing env var, ConfigMap key or Secret to the Deployment and redeploy.
3. Validate configuration at startup with a clear error message, and use a readiness probe so a
   bad release never receives traffic.
