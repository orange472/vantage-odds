"""Model-family plugin discovery tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from prediction.models.registry import PluginDiscoveryError, discover_model_families


def test_live_spread_manifest_discovers_without_shared_registry_edit() -> None:
    """The live-spread package is discovered from its manifest."""
    discovered = discover_model_families(Path("prediction/models"))

    assert "live_spread" in discovered
    assert "market_forecasting" in discovered
    assert discovered["live_spread"].feature_builder_entrypoint == (
        "prediction.models.live_spread.feature_builder:build_candidate_frame"
    )
    assert discovered["market_forecasting"].label_definitions == [
        "future_fair_probability.logit_delta.v1"
    ]


def test_missing_manifest_fails_closed(tmp_path) -> None:
    """A directory without a manifest is not loadable by direct request."""
    from prediction.models.registry import load_manifest

    with pytest.raises(PluginDiscoveryError, match="missing manifest"):
        load_manifest(tmp_path / "missing.json")


def test_unsupported_context_field_fails_as_framework_gap(tmp_path) -> None:
    """Plugins cannot silently require unsupported shared context fields."""
    manifest_dir = tmp_path / "bad"
    manifest_dir.mkdir()
    _write_manifest(
        manifest_dir / "manifest.json",
        model_family="bad_family",
        required_context_fields=["unsupported_field"],
    )

    with pytest.raises(PluginDiscoveryError, match="unsupported context fields"):
        discover_model_families(tmp_path)


def test_duplicate_model_family_fails_closed(tmp_path) -> None:
    """Two manifests cannot claim the same model family."""
    for name in ["a", "b"]:
        manifest_dir = tmp_path / name
        manifest_dir.mkdir()
        _write_manifest(manifest_dir / "manifest.json", model_family="live_spread")

    with pytest.raises(PluginDiscoveryError, match="duplicate model family"):
        discover_model_families(tmp_path)


def test_import_failure_fails_closed(tmp_path) -> None:
    """A manifest with an invalid entrypoint is not loadable."""
    manifest_dir = tmp_path / "bad_import"
    manifest_dir.mkdir()
    _write_manifest(
        manifest_dir / "manifest.json",
        model_family="live_spread",
        feature_builder_entrypoint="prediction.models.live_spread.nope:missing",
    )

    with pytest.raises(PluginDiscoveryError, match="cannot import entrypoint"):
        discover_model_families(tmp_path)


def test_malformed_entrypoint_syntax_fails_closed(tmp_path) -> None:
    """Entrypoints must include a module and attribute separator."""
    manifest_dir = tmp_path / "bad_syntax"
    manifest_dir.mkdir()
    _write_manifest(
        manifest_dir / "manifest.json",
        model_family="live_spread",
        feature_builder_entrypoint="prediction.models.live_spread.plugin",
    )

    with pytest.raises(PluginDiscoveryError, match="invalid entrypoint"):
        discover_model_families(tmp_path)


def test_entrypoint_escape_fails_closed(tmp_path) -> None:
    """Model-family manifests cannot point hooks outside their own package."""
    manifest_dir = tmp_path / "escape"
    manifest_dir.mkdir()
    _write_manifest(
        manifest_dir / "manifest.json",
        model_family="escape",
        feature_builder_entrypoint=(
            "prediction.models.live_spread.feature_builder:build_candidate_frame"
        ),
    )

    with pytest.raises(PluginDiscoveryError, match="escapes model-family boundary"):
        discover_model_families(tmp_path)


def test_label_builder_entrypoint_escape_fails_closed(tmp_path) -> None:
    """Optional label-builder entrypoints obey model-family boundaries."""
    manifest_dir = tmp_path / "label_escape"
    manifest_dir.mkdir()
    _write_manifest(
        manifest_dir / "manifest.json",
        model_family="label_escape",
        feature_builder_entrypoint="prediction.models.label_escape.plugin:features",
        training_entrypoint="prediction.models.label_escape.plugin:training",
        evaluation_config_entrypoint="prediction.models.label_escape.plugin:evaluation",
        backtest_config_entrypoint="prediction.models.label_escape.plugin:backtest",
        label_builder_entrypoint="prediction.models.live_spread.plugin:training_config",
    )

    with pytest.raises(PluginDiscoveryError, match="escapes model-family boundary"):
        discover_model_families(tmp_path)


def test_label_builder_import_failure_fails_closed(tmp_path) -> None:
    """An in-family missing label-builder hook fails import validation."""
    manifest_dir = tmp_path / "market_forecasting"
    manifest_dir.mkdir()
    _write_manifest(
        manifest_dir / "manifest.json",
        model_family="market_forecasting",
        feature_builder_entrypoint=(
            "prediction.models.market_forecasting.feature_builder:build_candidate_frame"
        ),
        training_entrypoint="prediction.models.market_forecasting.plugin:training_config",
        evaluation_config_entrypoint=(
            "prediction.models.market_forecasting.plugin:evaluation_config"
        ),
        backtest_config_entrypoint="prediction.models.market_forecasting.plugin:backtest_config",
        label_builder_entrypoint=(
            "prediction.models.market_forecasting.plugin:missing_label_builder"
        ),
    )

    with pytest.raises(PluginDiscoveryError, match="cannot import entrypoint"):
        discover_model_families(tmp_path)


def _write_manifest(
    path: Path,
    *,
    model_family: str,
    required_context_fields: list[str] | None = None,
    feature_builder_entrypoint: str = (
        "prediction.models.live_spread.feature_builder:build_candidate_frame"
    ),
    training_entrypoint: str = "prediction.models.live_spread.plugin:training_config",
    evaluation_config_entrypoint: str = (
        "prediction.models.live_spread.plugin:evaluation_config"
    ),
    backtest_config_entrypoint: str = (
        "prediction.models.live_spread.plugin:backtest_config"
    ),
    label_builder_entrypoint: str | None = None,
) -> None:
    payload = {
        "artifact_compatibility": {
            "min_engine_contract_version": "engine_event_envelope.fixture.v1",
            "supported_artifact_manifest_versions": ["model_artifact_manifest.v1"],
            "supported_feature_schema_versions": ["feature_schema.v1"],
        },
        "backtest_config_entrypoint": backtest_config_entrypoint,
        "evaluation_config_entrypoint": evaluation_config_entrypoint,
        "feature_builder_entrypoint": feature_builder_entrypoint,
        "label_builder_entrypoint": label_builder_entrypoint,
        "label_definitions": ["home_spread_cover.final_margin_gt_threshold.v1"],
        "model_family": model_family,
        "model_version": "toy_fixture_v1",
        "optional_context_joins": [],
        "required_context_fields": required_context_fields
        or ["event_id", "sport_key", "market_key", "game_state"],
        "training_entrypoint": training_entrypoint,
    }
    path.write_text(json.dumps(payload, sort_keys=True))
