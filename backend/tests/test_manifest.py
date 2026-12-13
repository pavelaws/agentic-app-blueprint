import pytest
from pydantic import ValidationError

from app.config import REPO_ROOT
from app.engine.manifest import Manifest, discover_manifests
from app.engine.registry import get_node


def test_every_application_manifest_is_valid_and_uses_registered_nodes():
    manifests = discover_manifests(REPO_ROOT / "applications")
    assert "scientific-reporting" in manifests
    for manifest in manifests.values():
        for node in manifest.workflow.nodes:
            get_node(node)  # raises if a manifest references an unknown node
        assert manifest.prompt(manifest.agent.prompt)
        assert manifest.prompt(manifest.extraction.prompt)


def test_manifest_rejects_out_of_range_values():
    with pytest.raises(ValidationError):
        Manifest.model_validate(
            {
                "application": {"id": "x", "name": "x", "version": "1"},
                "inputs": [],
                "workflow": {"nodes": ["ingest"]},
                "agent": {"confidence_threshold": 1.5},
            }
        )
