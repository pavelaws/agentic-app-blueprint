from pathlib import Path

import pytest

from app.config import REPO_ROOT, Settings

SAMPLES = REPO_ROOT / "applications" / "scientific_reporting" / "samples"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        model_provider="stub",
        artifact_store="local",
        artifacts_dir=tmp_path / "artifacts",
        cache_dir=tmp_path / "cache",
        checkpointer="memory",
        engine_mode="local",
        auth_mode="dev",
        frontend_dist=tmp_path / "no-frontend",
    )


@pytest.fixture
def sample_files() -> dict[str, Path]:
    return {
        "plan": SAMPLES / "validation_plan.txt",
        "lab_results": SAMPLES / "lab_results.csv",
        "template": SAMPLES / "report_template.docx",
    }
