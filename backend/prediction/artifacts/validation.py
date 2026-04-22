"""Fail-closed artifact manifest validation."""

from __future__ import annotations

from prediction.artifacts.contracts import ModelArtifactManifestV1
from prediction.core.contracts.features import FeatureSchemaV1
from prediction.core.hashing.canonical import assert_model_hash, canonical_sha256


class ArtifactValidationError(ValueError):
    """Raised when an artifact manifest or schema is incompatible."""


def validate_artifact_manifest(
    manifest: ModelArtifactManifestV1,
    feature_schema: FeatureSchemaV1,
) -> None:
    """Validate manifest hashes and selected schema compatibility."""
    _validate_manifest_hashes(manifest, feature_schema)
    _validate_manifest_feature_schema(manifest, feature_schema)
    _validate_feature_selection_hash(manifest, feature_schema)
    _validate_feature_builder_identity(manifest, feature_schema)


def _validate_manifest_hashes(
    manifest: ModelArtifactManifestV1,
    feature_schema: FeatureSchemaV1,
) -> None:
    """Validate manifest and feature schema self-hashes."""
    assert_model_hash(manifest, "canonical_hash")
    assert_model_hash(feature_schema, "canonical_hash")


def _validate_manifest_feature_schema(
    manifest: ModelArtifactManifestV1,
    feature_schema: FeatureSchemaV1,
) -> None:
    """Validate manifest references to the frozen feature schema."""
    if manifest.feature_schema.schema_version != feature_schema.schema_version:
        raise ArtifactValidationError("feature schema version mismatch")
    if manifest.feature_schema.schema_hash != feature_schema.canonical_hash:
        raise ArtifactValidationError("feature schema hash mismatch")
    if manifest.feature_schema.selected_columns != feature_schema.selected_columns:
        raise ArtifactValidationError("selected feature columns mismatch")


def _validate_feature_selection_hash(
    manifest: ModelArtifactManifestV1,
    feature_schema: FeatureSchemaV1,
) -> None:
    """Validate the selected columns hash recorded by feature selection."""
    selected_columns_hash = canonical_sha256(feature_schema.selected_columns)
    if manifest.feature_selection.selected_columns_hash != selected_columns_hash:
        raise ArtifactValidationError("selected columns hash mismatch")


def _validate_feature_builder_identity(
    manifest: ModelArtifactManifestV1,
    feature_schema: FeatureSchemaV1,
) -> None:
    """Validate feature-builder version and config identity."""
    if manifest.feature_builder.version != feature_schema.feature_builder_version:
        raise ArtifactValidationError("feature builder version mismatch")
    if manifest.feature_builder.config_hash != feature_schema.feature_builder_config_hash:
        raise ArtifactValidationError("feature builder config hash mismatch")
