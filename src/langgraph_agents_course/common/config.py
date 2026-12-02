from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Settings:
    """Rutas y opciones comunes, sin cargar ni imprimir secretos."""

    repo_root: Path
    data_dir: Path
    artifact_dir: Path
    video_asset_dir: Path
    ollama_base_url: str


def get_settings() -> Settings:
    default_video_assets = (
        REPO_ROOT.parent
        / "AI-academy-n-coach"
        / "video-studio"
        / "assets"
        / "lg-es"
    )
    return Settings(
        repo_root=REPO_ROOT,
        data_dir=REPO_ROOT / "data" / "meridian",
        artifact_dir=Path(
            os.getenv("LANGGRAPH_COURSE_ARTIFACT_DIR", REPO_ROOT / "artifacts")
        ),
        video_asset_dir=Path(
            os.getenv("LANGGRAPH_COURSE_VIDEO_ASSET_DIR", default_video_assets)
        ),
        ollama_base_url=os.getenv(
            "OLLAMA_BASE_URL", "http://localhost:11434"
        ),
    )
