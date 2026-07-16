import io
import json

import numpy as np
import pytest
from astropy.io import fits
from fastapi.testclient import TestClient

from app.ai import explain
from app.analysis import analyze
from app.config import get_settings
from app.main import app
from app.schemas import AIInsight


def csv_bytes(x: np.ndarray, y: np.ndarray) -> bytes:
    rows = ["time,flux", *(f"{a:.8f},{b:.8f}" for a, b in zip(x, y))]
    return "\n".join(rows).encode()


def test_robust_method_detects_injected_anomaly():
    x = np.arange(40, dtype=float)
    y = 1 + 0.01 * np.sin(x)
    y[31] = 4
    result = analyze("curve.csv", csv_bytes(x, y))
    assert result.stats.valid == 40
    assert any(item.index == 31 for item in result.anomalies)
    assert result.diagnostics.anomaly_method == "robust_zscore"
    assert result.sha256


@pytest.mark.parametrize("method", ["zscore", "iqr", "isolation_forest"])
def test_advanced_anomaly_methods_execute(method: str):
    rng = np.random.default_rng(8)
    x = np.arange(80, dtype=float)
    y = rng.normal(10, 0.1, 80)
    y[-1] = 15
    result = analyze("series.csv", csv_bytes(x, y), anomaly_method=method, threshold=2.0)
    assert result.diagnostics.anomaly_method == method
    assert result.anomalies
    assert np.isfinite(result.diagnostics.signal_to_noise)


def test_lomb_scargle_recovers_known_period():
    rng = np.random.default_rng(42)
    x = np.sort(rng.uniform(0, 40, 180))
    y = 2 + 0.3 * np.sin(2 * np.pi * x / 4.0) + rng.normal(0, 0.015, x.size)
    result = analyze("periodic.csv", csv_bytes(x, y))
    assert result.period_candidate == pytest.approx(4.0, rel=0.06)
    assert result.diagnostics.period_power is not None
    assert result.diagnostics.false_alarm_probability is not None
    assert result.diagnostics.false_alarm_probability < 0.05
    assert result.diagnostics.period_reliable is True


def test_bls_recovers_blind_transit_and_resolves_half_period_alias():
    rng = np.random.default_rng(2026)
    x = np.arange(0, 18, 0.05)
    period, epoch, duration, depth = 2.75, 0.61, 0.19, 0.024
    distance = np.abs(((x - epoch + period / 2) % period) - period / 2)
    y = 1 + rng.normal(0, 0.0013, x.size)
    y[distance <= duration / 2] -= depth
    result = analyze("blind_observation.csv", csv_bytes(x, y))
    diagnostics = result.diagnostics
    assert result.period_candidate == pytest.approx(period, abs=0.04)
    assert diagnostics.period_method == "box_least_squares"
    assert diagnostics.bls_period == pytest.approx(period, abs=0.04)
    assert diagnostics.transit_depth == pytest.approx(depth, abs=0.004)
    assert diagnostics.transit_signal_to_noise and diagnostics.transit_signal_to_noise > 7
    assert diagnostics.observed_transits >= 6
    assert diagnostics.odd_even_difference_sigma is not None
    assert diagnostics.secondary_eclipse_snr is not None
    assert diagnostics.period_reliable is True
    assert diagnostics.phase and diagnostics.phase_flux and diagnostics.phase_model
    assert diagnostics.uncertainty_source == "robust scatter estimate"
    assert diagnostics.bls_signal_detection_efficiency and diagnostics.bls_signal_detection_efficiency > 5
    assert diagnostics.in_transit_points >= 20
    assert diagnostics.residual_rms and diagnostics.residual_rms < 0.005
    assert diagnostics.candidate_disposition == "transit_like_candidate"
    assert "alternate_detrending_not_tested" in diagnostics.vetting_flags


def test_noise_only_series_is_not_promoted_to_reliable_transit():
    rng = np.random.default_rng(17)
    x = np.arange(0, 15, 0.05)
    y = 1 + rng.normal(0, 0.002, x.size)
    result = analyze("noise.csv", csv_bytes(x, y))
    if result.diagnostics.period_method == "box_least_squares":
        assert result.diagnostics.period_reliable is False


def test_flat_signal_has_finite_diagnostics():
    x = np.arange(20, dtype=float)
    result = analyze("flat.csv", csv_bytes(x, np.ones_like(x)))
    assert result.stats.std == 0
    assert result.diagnostics.signal_to_noise == 0
    assert result.anomalies == []


def test_fits_image_is_processed_without_modification():
    image = np.arange(64, dtype="float32").reshape(8, 8)
    stream = io.BytesIO()
    fits.PrimaryHDU(image).writeto(stream)
    original = stream.getvalue()
    result = analyze("sky.fits", original)
    assert result.kind == "fits"
    assert result.stats.valid == 8
    assert result.sha256
    assert stream.getvalue() == original


def test_json_catalog_is_supported():
    records = [{"time": i, "flux": 1 + i / 100} for i in range(12)]
    result = analyze("catalog.json", json.dumps(records).encode())
    assert result.stats.valid == 12
    assert result.columns == ["time", "flux"]


def test_api_health_demo_and_bad_format():
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    demo = client.get("/api/v1/demo")
    assert demo.status_code == 200
    assert "diagnostics" in demo.json()
    response = client.post("/api/v1/analyze", files={"file": ("bad.exe", b"abc")})
    assert response.status_code == 422


def test_ai_configuration_lifecycle_is_session_only():
    client = TestClient(app)
    settings = get_settings()
    previous = settings.openai_api_key
    try:
        client.delete("/api/v1/ai/config")
        assert client.get("/api/v1/ai/status").json()["configured"] is False
        configured = client.post("/api/v1/ai/config", json={"api_key": "test-key-that-is-long-enough-123", "model": "test-model"})
        assert configured.status_code == 200
        assert configured.json()["configured"] is True
        assert "api_key" not in configured.json()
        assert client.delete("/api/v1/ai/config").json()["configured"] is False
    finally:
        settings.openai_api_key = previous


def test_openai_structured_response_is_mocked(monkeypatch):
    result = analyze("curve.csv", csv_bytes(np.arange(20), np.sin(np.arange(20))))
    expected = AIInsight(title="Mock", summary="Solo evidencia", evidence=["dato"], limitations=["límite"], recommended_actions=["revisar"], confidence=0.8, disclaimer="preliminar", source="mock")

    class FakeResponses:
        def parse(self, **_kwargs):
            return type("Response", (), {"output_parsed": expected})()

    class FakeOpenAI:
        def __init__(self, **_kwargs):
            self.responses = FakeResponses()

    settings = get_settings()
    previous = settings.openai_api_key
    settings.openai_api_key = "mock-key"
    monkeypatch.setattr("app.ai.OpenAI", FakeOpenAI)
    try:
        answer = explain(result, "¿Qué ves?")
        assert answer.title == "Mock"
        assert answer.source.startswith("OpenAI")
    finally:
        settings.openai_api_key = previous
