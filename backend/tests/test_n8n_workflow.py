import json
from pathlib import Path
import re
from typing import Any


WORKFLOW_PATH = (
    Path(__file__).resolve().parents[2]
    / "n8n"
    / "workflows"
    / "website-support-intake.json"
)


def _reachable_nodes(
    workflow: dict[str, Any],
    start_name: str,
) -> set[str]:
    connections = workflow["connections"]
    visited: set[str] = set()
    pending = [start_name]
    while pending:
        current = pending.pop()
        if current in visited:
            continue
        visited.add(current)
        for output in connections.get(current, {}).get("main", []):
            pending.extend(
                connection["node"]
                for connection in output
            )
    return visited


def test_website_intake_workflow_is_valid_and_fully_connected() -> None:
    workflow = json.loads(WORKFLOW_PATH.read_text(encoding="utf-8"))
    nodes = workflow["nodes"]
    names = {node["name"] for node in nodes}

    assert len(names) == len(nodes)
    assert workflow["active"] is False
    assert workflow["settings"]["saveDataErrorExecution"] == "none"
    assert workflow["settings"]["saveDataSuccessExecution"] == "none"
    assert {"Website support submission", "Respond success"} <= names
    assert {"Respond invalid input", "Respond backend failure", "Respond network failure"} <= names

    for source, output_map in workflow["connections"].items():
        assert source in names
        for output in output_map["main"]:
            for connection in output:
                assert connection["node"] in names

    reachable = _reachable_nodes(workflow, "Website support submission")
    assert names <= reachable
    assert {
        "Resolve customer",
        "Create ticket",
        "Classify ticket",
        "Generate response draft",
        "Respond success",
        "Respond invalid input",
        "Respond backend failure",
        "Respond network failure",
    } <= reachable


def test_workflow_uses_safe_credentials_idempotency_and_bounded_retries() -> None:
    workflow = json.loads(WORKFLOW_PATH.read_text(encoding="utf-8"))
    http_nodes = [
        node
        for node in workflow["nodes"]
        if node["type"] == "n8n-nodes-base.httpRequest"
    ]

    assert len(http_nodes) == 8
    for node in http_nodes:
        assert node["parameters"]["authentication"] == "genericCredentialType"
        assert node["parameters"]["genericAuthType"] == "httpHeaderAuth"
        credential = node["credentials"]["httpHeaderAuth"]
        assert credential["id"] == "REPLACE_WITH_N8N_HEADER_AUTH_CREDENTIAL_ID"
        assert node["parameters"]["options"]["timeout"] > 0
        assert node["retryOnFail"] is True
        assert node["maxTries"] == 2
        assert node["waitBetweenTries"] == 1000
        assert node["parameters"]["options"]["response"]["response"]["neverError"]
        assert node["parameters"]["url"].startswith("={{ ")
        assert node["parameters"]["url"].endswith(" }}")

    operation_nodes = {
        "ticket": ("Create ticket", "Retry ticket creation"),
        "classification": ("Classify ticket", "Retry ticket classification"),
        "draft": ("Generate response draft", "Retry draft generation"),
    }
    by_name = {node["name"]: node for node in http_nodes}
    for operation, names in operation_nodes.items():
        for name in names:
            headers = by_name[name]["parameters"]["headerParameters"]["parameters"]
            key_header = next(
                header for header in headers
                if header["name"] == "Idempotency-Key"
            )
            assert operation in key_header["value"]

    retry_checks = [
        node
        for node in workflow["nodes"]
        if node["name"].startswith("Check ")
        and "retry response" not in node["name"]
    ]
    assert len(retry_checks) == 4
    assert all(
        "status === 429" in node["parameters"]["jsCode"]
        and "status < 600" in node["parameters"]["jsCode"]
        for node in retry_checks
    )
    wait_nodes = [
        node for node in workflow["nodes"]
        if node["type"] == "n8n-nodes-base.wait"
    ]
    assert len(wait_nodes) == 4
    for node in wait_nodes:
        assert node["parameters"]["amount"] == 1
        assert node["parameters"]["unit"] == "seconds"


def test_workflow_has_no_embedded_secret_or_customer_message_response() -> None:
    workflow_text = WORKFLOW_PATH.read_text(encoding="utf-8")
    workflow = json.loads(workflow_text)
    nodes = workflow["nodes"]

    assert "REPLACE_WITH_DEPLOYED_HTTPS_API_HOST" in workflow_text
    assert "localhost" not in workflow_text.lower()
    assert "N8N_INTEGRATION_SECRET" not in workflow_text
    assert "X-N8N-Integration-Key" not in workflow_text
    assert "test-only" not in workflow_text
    assert all(
        "approve" not in node["name"].lower()
        and "send email" not in node["name"].lower()
        and "telegram" not in node["name"].lower()
        for node in nodes
    )
    names = {node["name"] for node in nodes}
    for node in nodes:
        text = json.dumps(node["parameters"])
        for referenced_node in re.findall(r"\$\(['\"]([^'\"]+)['\"]\)", text):
            assert referenced_node in names
    success_node = next(
        node for node in nodes if node["name"] == "Build webhook result"
    )
    assert "draft: $json.draft" in success_node["parameters"]["jsCode"]
    assert "response_text" not in success_node["parameters"]["jsCode"]
