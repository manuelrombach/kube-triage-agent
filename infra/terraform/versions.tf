terraform {
  required_version = ">= 1.6"

  required_providers {
    grafana = {
      source  = "grafana/grafana"
      version = "~> 3.0"
    }
  }
}

# Credentials come from the environment (never committed):
#   export TF_VAR_grafana_url="$GRAFANA_URL"
#   export TF_VAR_grafana_service_account_token="$GRAFANA_SERVICE_ACCOUNT_TOKEN_TERRAFORM"
provider "grafana" {
  url  = var.grafana_url
  auth = var.grafana_service_account_token
}
