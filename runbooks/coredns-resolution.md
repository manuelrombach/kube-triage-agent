# Runbook: DNS resolution failures (CoreDNS)

**Symptoms:** logs show `no such host` or `temporary failure in name resolution`, intermittent
5xx on calls to other services, CoreDNS SERVFAIL responses (`coredns_dns_responses_total`).

## Remediation
1. Check that the CoreDNS pods in `kube-system` are ready and not restarting.
2. Inspect the CoreDNS ConfigMap and upstream resolvers for typos or unreachable forwarders.
3. Scale CoreDNS up if query volume is high, and consider NodeLocal DNSCache.
