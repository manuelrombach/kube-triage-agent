# Runbook: OOMKilled / container restarts after a rollout

**Symptoms:** pod restarts climb, `kube_pod_container_status_last_terminated_reason{reason="OOMKilled"}`
is 1, exit code 137, memory working set sits at the container limit.

## Remediation
1. Confirm with a range query on `container_memory_working_set_bytes` against
   `kube_pod_container_resource_limits{resource="memory"}`.
2. If the restarts began with a rollout, roll back the release first (`kubectl rollout undo`).
3. Raise the memory limit only if the new baseline is legitimate; otherwise fix the leak or
   unbounded cache introduced by the release.
4. Keep requests close to limits for memory so the scheduler places the pod realistically.
