from pydantic import BaseModel, Field


class Stats(BaseModel):
    count: int
    valid: int
    missing: int
    mean: float
    median: float
    std: float
    minimum: float
    maximum: float


class Anomaly(BaseModel):
    index: int
    value: float
    score: float
    reason: str


class Diagnostics(BaseModel):
    analysis_mode: str
    anomaly_method: str
    anomaly_threshold: float
    signal_to_noise: float
    amplitude: float
    coefficient_of_variation: float
    sampling_cadence: float | None
    trend_slope: float
    period_power: float | None
    false_alarm_probability: float | None
    period_reliable: bool
    period_method: str
    lomb_scargle_period: float | None
    bls_period: float | None
    transit_duration: float | None
    transit_epoch: float | None
    transit_depth: float | None
    transit_depth_error: float | None
    transit_signal_to_noise: float | None
    observed_transits: int
    odd_transit_depth: float | None
    even_transit_depth: float | None
    odd_even_difference_sigma: float | None
    secondary_eclipse_depth: float | None
    secondary_eclipse_snr: float | None
    harmonic_warning: str | None
    uncertainty_source: str
    baseline_duration: float
    transit_duty_cycle: float | None
    in_transit_points: int
    bls_signal_detection_efficiency: float | None
    residual_rms: float | None
    candidate_disposition: str
    vetting_flags: list[str]
    phase: list[float]
    phase_flux: list[float]
    phase_model: list[float]
    method_notes: list[str]


class AnalysisResult(BaseModel):
    id: str
    filename: str
    sha256: str
    size_bytes: int
    kind: str
    columns: list[str]
    x_label: str
    y_label: str
    x: list[float]
    y: list[float]
    stats: Stats
    anomalies: list[Anomaly]
    quality_score: int = Field(ge=0, le=100)
    period_candidate: float | None = None
    warnings: list[str]
    diagnostics: Diagnostics


class AIInsight(BaseModel):
    title: str
    summary: str
    evidence: list[str]
    limitations: list[str]
    recommended_actions: list[str]
    confidence: float = Field(ge=0, le=1)
    disclaimer: str
    source: str


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    level: str = "student"


class AIStatus(BaseModel):
    configured: bool
    model: str
    reasoning_effort: str
    key_origin: str
    message: str


class AIConfig(BaseModel):
    api_key: str = Field(min_length=20, max_length=300)
    model: str = Field(min_length=2, max_length=100)
