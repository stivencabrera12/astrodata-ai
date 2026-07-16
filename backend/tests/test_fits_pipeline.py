import io

import numpy as np
import pytest
from astropy.io import fits

from app.astronomy.fits_pipeline import inspect_fits, pipeline_lesson, run_pipeline


def fits_bytes(data: np.ndarray, exposure: float = 30, date_obs: str = "2026-07-16T03:00:00", image_hdu: int = 0) -> bytes:
    header = fits.Header()
    header["EXPTIME"] = exposure
    header["DATE-OBS"] = date_obs
    header["GAIN"] = 1.7
    header["RDNOISE"] = 4.2
    header["CRPIX1"] = data.shape[1] / 2 + 1
    header["CRPIX2"] = data.shape[0] / 2 + 1
    header["CRVAL1"] = 120.0
    header["CRVAL2"] = -30.0
    header["CTYPE1"] = "RA---TAN"
    header["CTYPE2"] = "DEC--TAN"
    header["CD1_1"] = -0.0002777778
    header["CD1_2"] = 0.0
    header["CD2_1"] = 0.0
    header["CD2_2"] = 0.0002777778
    stream = io.BytesIO()
    if image_hdu == 0:
        fits.PrimaryHDU(data.astype("float32"), header=header).writeto(stream)
    else:
        fits.HDUList([fits.PrimaryHDU(), fits.ImageHDU(data.astype("float32"), header=header, name="SCI")]).writeto(stream)
    return stream.getvalue()


def gaussian_scene(target_flux: float, shape=(96, 96)) -> np.ndarray:
    y, x = np.mgrid[:shape[0], :shape[1]]
    image = np.full(shape, 200.0)
    for cx, cy, flux, sigma in [(48, 48, target_flux, 1.7), (25, 30, 7000, 1.8), (70, 27, 6500, 1.9), (68, 72, 6000, 1.7), (28, 70, 5500, 1.8)]:
        amplitude = flux / (2 * np.pi * sigma**2)
        image += amplitude * np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * sigma**2))
    return image


@pytest.fixture
def calibrated_dataset():
    rng = np.random.default_rng(123)
    shape = (96, 96)
    bias_level = 100.0
    dark_rate = 0.3
    exposure = 30.0
    yy, xx = np.mgrid[:shape[0], :shape[1]]
    flat = 0.88 + 0.22 * xx / shape[1] + 0.04 * yy / shape[0]
    biases = [(f"bias-{i}.fits", fits_bytes(rng.normal(bias_level, 1.2, shape), exposure=0.001)) for i in range(5)]
    darks = [(f"dark-{i}.fits", fits_bytes(rng.normal(bias_level + dark_rate * exposure, 1.4, shape), exposure=exposure)) for i in range(5)]
    flats = []
    for i in range(5):
        raw_flat = bias_level + dark_rate * exposure + 18000 * flat + rng.normal(0, 3, shape)
        flats.append((f"flat-{i}.fits", fits_bytes(raw_flat, exposure=exposure)))
    science = []
    for index, target_flux in enumerate([5000, 8200, 4700]):
        scene = gaussian_scene(target_flux, shape)
        raw = bias_level + dark_rate * exposure + scene * flat + rng.normal(0, 2.2, shape)
        science.append((f"science-{index}.fits", fits_bytes(raw, exposure=exposure, date_obs=f"2026-07-{16+index:02d}T03:00:00")))
    return science, biases, darks, flats


def test_hdu_inspection_and_selection():
    content = fits_bytes(gaussian_scene(5000), image_hdu=1)
    inspection = inspect_fits("multi.fits", content)
    assert inspection.hdu_count == 2
    assert inspection.hdus[1].name == "SCI"
    assert inspection.hdus[1].has_celestial_wcs is True
    result = run_pipeline([("multi.fits", content)], hdu_index=1, target_ra=120, target_dec=-30)
    assert result.selected_hdu == 1
    assert result.observations[0].detected_sources >= 4


def test_complete_calibration_photometry_time_and_validation(calibrated_dataset):
    science, biases, darks, flats = calibrated_dataset
    result = run_pipeline(
        science, biases, darks, flats, hdu_index=0, detection_sigma=5, fwhm=3.5,
        aperture_radius=5, gain=1.7, read_noise=4.2, target_ra=120, target_dec=-30,
        observatory_longitude=-70.403, observatory_latitude=-24.625, observatory_height=2635,
    )
    assert result.calibration.bias_applied
    assert result.calibration.dark_applied
    assert result.calibration.flat_applied
    assert result.wcs.valid
    assert result.wcs.pixel_scale_arcsec == pytest.approx(1.0, rel=0.02)
    assert len(result.observations) == 3
    assert all(observation.detected_sources >= 5 for observation in result.observations)
    assert all(observation.target_flux_error and observation.target_flux_error > 0 for observation in result.observations)
    assert all(observation.differential_magnitude is not None for observation in result.observations)
    assert all(observation.time.bjd_tdb is not None for observation in result.observations)
    assert result.validation.target_measurements == 3
    assert result.validation.reduced_chi_square and result.validation.reduced_chi_square > 1
    assert result.validation.independently_supported is True
    assert result.catalog.queried is False


def test_missing_calibrations_are_explicit(calibrated_dataset):
    science, _, _, _ = calibrated_dataset
    result = run_pipeline(science[:1], target_ra=120, target_dec=-30)
    assert not result.calibration.bias_applied
    assert any("tres tipos" in warning for warning in result.warnings)


def test_shape_mismatch_is_rejected(calibrated_dataset):
    science, biases, darks, flats = calibrated_dataset
    bad_bias = [("bad.fits", fits_bytes(np.ones((32, 32))))]
    with pytest.raises(ValueError, match="forma"):
        run_pipeline(science[:1], bad_bias, darks, flats)


def test_bilingual_lessons_cover_the_same_pipeline():
    spanish = pipeline_lesson("es")
    english = pipeline_lesson("en")
    assert len(spanish["stages"]) == len(english["stages"]) == 6
    assert spanish["stages"][0]["id"] == english["stages"][0]["id"] == "calibration"
    with pytest.raises(ValueError):
        pipeline_lesson("fr")
