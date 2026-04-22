"""Model-family manifest discovery."""

from __future__ import annotations

import importlib
from pathlib import Path

from pydantic import Field

from prediction.core.contracts.common import PredictionBaseModel

SUPPORTED_CONTEXT_FIELDS: set[str] = {
    "event_id",
    "sport_key",
    "market_key",
    "side_key",
    "side_role",
    "line",
    "game_state",
    "market_state",
    "streaming_window",
}


class ArtifactCompatibilityV1(PredictionBaseModel):
    """Artifact compatibility declaration in a model-family manifest."""

    min_engine_contract_version: str
    supported_feature_schema_versions: list[str]
    supported_artifact_manifest_versions: list[str]


class ModelFamilyManifestV1(PredictionBaseModel):
    """Model-family plugin manifest loaded from a package directory."""

    model_family: str
    model_version: str
    label_definitions: list[str]
    required_context_fields: list[str]
    optional_context_joins: list[str] = Field(default_factory=list)
    feature_builder_entrypoint: str
    label_builder_entrypoint: str | None = None
    training_entrypoint: str
    evaluation_config_entrypoint: str
    backtest_config_entrypoint: str
    artifact_compatibility: ArtifactCompatibilityV1


class PluginDiscoveryError(ValueError):
    """Raised when model-family plugin discovery fails closed."""


def load_manifest(path: Path) -> ModelFamilyManifestV1:
    """Load one model-family manifest from JSON."""
    if not path.exists():
        raise PluginDiscoveryError(f"missing manifest: {path}")
    manifest = ModelFamilyManifestV1.model_validate_json(path.read_text())
    unsupported = sorted(
        set(manifest.required_context_fields) - SUPPORTED_CONTEXT_FIELDS
    )
    if unsupported:
        raise PluginDiscoveryError(
            f"{manifest.model_family} requires unsupported context fields: "
            f"{unsupported}"
        )
    _validate_entrypoint_boundaries(manifest)
    _import_entrypoint(manifest.feature_builder_entrypoint)
    if manifest.label_builder_entrypoint is not None:
        _import_entrypoint(manifest.label_builder_entrypoint)
    _import_entrypoint(manifest.training_entrypoint)
    _import_entrypoint(manifest.evaluation_config_entrypoint)
    _import_entrypoint(manifest.backtest_config_entrypoint)
    return manifest


def discover_model_families(root: Path) -> dict[str, ModelFamilyManifestV1]:
    """Discover model-family manifests below a models root."""
    discovered: dict[str, ModelFamilyManifestV1] = {}
    for manifest_path in sorted(root.glob("*/manifest.json")):
        manifest = load_manifest(manifest_path)
        if manifest.model_family in discovered:
            raise PluginDiscoveryError(f"duplicate model family: {manifest.model_family}")
        discovered[manifest.model_family] = manifest
    return discovered


def _import_entrypoint(entrypoint: str) -> object:
    module_name, separator, attr_name = entrypoint.partition(":")
    if not separator or not module_name or not attr_name:
        raise PluginDiscoveryError(f"invalid entrypoint: {entrypoint}")
    try:
        module = importlib.import_module(module_name)
        return getattr(module, attr_name)
    except (ImportError, AttributeError) as exc:
        raise PluginDiscoveryError(f"cannot import entrypoint: {entrypoint}") from exc


def _validate_entrypoint_boundaries(manifest: ModelFamilyManifestV1) -> None:
    prefix = f"prediction.models.{manifest.model_family}."
    entrypoints = [
        manifest.feature_builder_entrypoint,
        manifest.training_entrypoint,
        manifest.evaluation_config_entrypoint,
        manifest.backtest_config_entrypoint,
    ]
    if manifest.label_builder_entrypoint is not None:
        entrypoints.append(manifest.label_builder_entrypoint)
    for entrypoint in entrypoints:
        module_name = entrypoint.partition(":")[0]
        if not module_name.startswith(prefix):
            raise PluginDiscoveryError(
                f"{manifest.model_family} entrypoint escapes model-family boundary: "
                f"{entrypoint}"
            )
