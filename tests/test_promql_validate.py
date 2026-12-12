"""Unit tests for the deterministic PromQL/LogQL validator used by the evals (free)."""

import pytest

from evals.promql_validate import logql_errors, promql_errors


@pytest.mark.parametrize(
    "query",
    [
        'sum(rate(http_requests_total{status=~"5..",job="demo-app"}[5m])) by (path)',
        "histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[5m])) by (le))",
        'kube_pod_container_status_last_terminated_reason{reason="OOMKilled"} == 1',
        "up",
    ],
)
def test_valid_promql(query: str) -> None:
    assert promql_errors(query) == []


@pytest.mark.parametrize(
    "query",
    [
        "",
        "sum(rate(foo[5m])",
        'foo{status=~"5.."',
        "foo{status=5xx}",
        "foo{}",
        "rate(foo[5x])",
        "foo +",
    ],
)
def test_invalid_promql(query: str) -> None:
    assert promql_errors(query)


@pytest.mark.parametrize(
    "query",
    [
        '{app="demo-app"} |= "error"',
        'sum(count_over_time({namespace="default"} | json | level="error" [5m]))',
        '{app="demo-app"} |~ "timeout|refused" != "health"',
    ],
)
def test_valid_logql(query: str) -> None:
    assert logql_errors(query) == []


@pytest.mark.parametrize("query", ["", 'app="demo-app"', '{app="demo-app"', "{app=~}"])
def test_invalid_logql(query: str) -> None:
    assert logql_errors(query)
