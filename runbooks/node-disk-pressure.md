# Runbook: node DiskPressure and pod evictions

**Symptoms:** pods evicted, node condition `DiskPressure`, `node_filesystem_avail_bytes` close
to zero on the node root or image filesystem, kubelet logs about image garbage collection.

## Remediation
1. Free space: prune unused images and rotate or truncate large container logs.
2. Enlarge the volume if usage is legitimate.
3. Set `ephemeral-storage` requests and limits so one workload cannot fill the node.
