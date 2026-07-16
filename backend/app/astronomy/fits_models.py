from pydantic import BaseModel, Field


class HDUInfo(BaseModel):
    index: int
    name: str
    kind: str
    shape: list[int] | None
    dtype: str | None
    header: dict[str, str | int | float | bool | None]
    has_celestial_wcs: bool


class FitsInspection(BaseModel):
    filename: str
    sha256: str
    hdu_count: int
    hdus: list[HDUInfo]


class CalibrationSummary(BaseModel):
    bias_frames: int
    dark_frames: int
    flat_frames: int
    bias_applied: bool
    dark_applied: bool
    flat_applied: bool
    science_exposure_seconds: float
    dark_exposure_seconds: float | None
    gain_electron_per_adu: float
    read_noise_electron: float
    steps: list[str]


class WCSSummary(BaseModel):
    available: bool
    valid: bool
    axes: list[str]
    center_ra_deg: float | None
    center_dec_deg: float | None
    pixel_scale_arcsec: float | None
    warning: str | None


class TimeSummary(BaseModel):
    date_obs_utc: str | None
    midpoint_jd_utc: float | None
    bjd_tdb: float | None
    barycentric_correction_seconds: float | None
    observatory_source: str | None
    warning: str | None


class SourceMeasurement(BaseModel):
    id: int
    x: float
    y: float
    ra_deg: float | None
    dec_deg: float | None
    peak: float
    flux: float
    flux_error: float
    snr: float
    instrumental_magnitude: float | None
    magnitude_error: float | None
    local_background: float
    sharpness: float | None
    roundness: float | None
    saturated: bool
    catalog_id: str | None = None
    catalog_magnitude: float | None = None
    catalog_separation_arcsec: float | None = None


class ObservationPhotometry(BaseModel):
    filename: str
    hdu_index: int
    shape: list[int]
    background_median: float
    background_rms: float
    detected_sources: int
    target_source_id: int | None
    target_flux: float | None
    target_flux_error: float | None
    differential_magnitude: float | None
    differential_magnitude_error: float | None
    reference_source_ids: list[int]
    time: TimeSummary
    sources: list[SourceMeasurement]
    preview: list[list[float]]


class CatalogSummary(BaseModel):
    provider: str
    queried: bool
    available: bool
    objects_returned: int
    matches: int
    message: str


class IndependentValidation(BaseModel):
    observations: int
    target_measurements: int
    reference_stability_percent: float | None
    target_variability_percent: float | None
    reduced_chi_square: float | None
    p_value: float | None
    independently_supported: bool
    conclusion: str


class FitsPipelineResult(BaseModel):
    pipeline_version: str
    selected_hdu: int
    calibration: CalibrationSummary
    wcs: WCSSummary
    catalog: CatalogSummary
    observations: list[ObservationPhotometry]
    validation: IndependentValidation
    warnings: list[str]
    methodology: list[str]


class PipelineLesson(BaseModel):
    language: str
    title: str
    introduction: str
    stages: list[dict[str, str | list[str]]]
    glossary: dict[str, str]
    scientific_limit: str

