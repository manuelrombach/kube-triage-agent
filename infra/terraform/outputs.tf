output "dashboard_url" {
  value       = grafana_dashboard.kubetriage.url
  description = "Path of the KubeTriage dashboard on the Grafana stack"
}
