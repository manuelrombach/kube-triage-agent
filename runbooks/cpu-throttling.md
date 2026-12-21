# Runbook: latency increase caused by CPU throttling

**Symptoms:** p95 latency up, no 5xx and no restarts, CPU usage flat at the CPU limit,
`container_cpu_cfs_throttled_periods_total` / `container_cpu_cfs_periods_total` is high.

## Remediation
1. Compare CPU usage with the container CPU limit; usage pinned at the limit confirms it.
2. Raise or remove the CPU limit (keep the request), since CFS throttling adds latency even at
   moderate average usage.
3. Scale out replicas or add an HPA on CPU if the load grew.
