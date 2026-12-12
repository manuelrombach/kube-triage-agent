resource "grafana_folder" "kubetriage" {
  title = "KubeTriage"
}

resource "grafana_dashboard" "kubetriage" {
  folder    = grafana_folder.kubetriage.uid
  overwrite = true
  config_json = templatefile("${path.module}/dashboard.json.tftpl", {
    prom_uid  = var.prometheus_datasource_uid
    tempo_uid = var.tempo_datasource_uid
  })
}

# Fires when more than `error_rate_threshold` of demo-app requests return 5xx for 5 minutes.
resource "grafana_rule_group" "demo_app" {
  name             = "demo-app"
  folder_uid       = grafana_folder.kubetriage.uid
  interval_seconds = 60

  rule {
    name      = "demo-app high 5xx error rate"
    condition = "C"
    for       = "5m"

    no_data_state  = "OK"
    exec_err_state = "Error"

    annotations = {
      summary     = "demo-app 5xx ratio is above ${var.error_rate_threshold * 100}%"
      description = "Run the triage agent: uv run python -m agent.main --incident \"High 5xx error rate on demo-app\""
    }
    labels = {
      severity = "warning"
      service  = "demo-app"
    }

    data {
      ref_id         = "A"
      datasource_uid = var.prometheus_datasource_uid
      relative_time_range {
        from = 600
        to   = 0
      }
      model = jsonencode({
        refId   = "A"
        instant = true
        expr    = "sum(rate(http_server_duration_milliseconds_count{job=\"demo-app\", http_status_code=~\"5..\"}[5m])) / sum(rate(http_server_duration_milliseconds_count{job=\"demo-app\"}[5m]))"
      })
    }

    data {
      ref_id         = "B"
      datasource_uid = "__expr__"
      relative_time_range {
        from = 0
        to   = 0
      }
      model = jsonencode({
        refId      = "B"
        type       = "reduce"
        expression = "A"
        reducer    = "last"
      })
    }

    data {
      ref_id         = "C"
      datasource_uid = "__expr__"
      relative_time_range {
        from = 0
        to   = 0
      }
      model = jsonencode({
        refId      = "C"
        type       = "threshold"
        expression = "B"
        conditions = [{
          evaluator = { type = "gt", params = [var.error_rate_threshold] }
        }]
      })
    }
  }
}
