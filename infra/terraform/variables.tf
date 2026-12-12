variable "grafana_url" {
  type        = string
  description = "Grafana Cloud stack URL, e.g. https://<stack>.grafana.net"
}

variable "grafana_service_account_token" {
  type        = string
  sensitive   = true
  description = "Service account token (Admin role needed for folders, dashboards, alert rules)"
}

variable "prometheus_datasource_uid" {
  type        = string
  default     = "grafanacloud-prom"
  description = "UID of the Prometheus datasource (Grafana Cloud default)"
}

variable "tempo_datasource_uid" {
  type        = string
  default     = "grafanacloud-traces"
  description = "UID of the Tempo datasource (Grafana Cloud default)"
}

variable "error_rate_threshold" {
  type        = number
  default     = 0.05
  description = "Alert when the demo-app 5xx ratio exceeds this fraction"
}
