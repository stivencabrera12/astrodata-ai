"""Advanced end-to-end stress case for a crowded, multi-night CCD field."""
import io
import time

import numpy as np
from astropy.io import fits

from app.astronomy.fits_pipeline import run_pipeline


def encode(data: np.ndarray, date: str, exposure: float = 45.0) -> bytes:
    header = fits.Header({
        "EXPTIME": exposure, "DATE-OBS": date, "GAIN": 1.4, "RDNOISE": 3.8,
        "SATURATE": 55000, "CRPIX1": 129.0, "CRPIX2": 129.0,
        "CRVAL1": 210.0, "CRVAL2": 22.0, "CTYPE1": "RA---TAN", "CTYPE2": "DEC--TAN",
        "CD1_1": -0.0002083333, "CD1_2": 0.0, "CD2_1": 0.0, "CD2_2": 0.0002083333,
    })
    stream = io.BytesIO()
    fits.PrimaryHDU(data.astype("float32"), header=header).writeto(stream)
    return stream.getvalue()


def crowded_scene(target_flux: float, rng: np.random.Generator) -> np.ndarray:
    shape = (256, 256)
    yy, xx = np.mgrid[:shape[0], :shape[1]]
    scene = np.full(shape, 300.0)
    positions = [(128, 128, target_flux)]
    for y in range(25, 235, 30):
        for x in range(25, 235, 30):
            if (x - 128) ** 2 + (y - 128) ** 2 > 18**2:
                positions.append((x, y, float(rng.uniform(3500, 9000))))
    for x, y, flux in positions:
        sigma = float(rng.uniform(1.5, 2.2))
        amplitude = flux / (2 * np.pi * sigma**2)
        scene += amplitude * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * sigma**2))
    return scene


def test_crowded_field_six_nights_with_bad_pixels_and_full_calibration():
    started = time.perf_counter()
    rng = np.random.default_rng(2026)
    shape = (256, 256)
    yy, xx = np.mgrid[:shape[0], :shape[1]]
    bias, dark_rate, exposure = 120.0, 0.18, 45.0
    flat_map = 0.82 + 0.28 * xx / shape[1] + 0.06 * np.sin(yy / 25)
    biases = [(f"bias-{i}.fits", encode(rng.normal(bias, 1.1, shape), "2026-07-10T20:00:00", .001)) for i in range(4)]
    darks = [(f"dark-{i}.fits", encode(rng.normal(bias + dark_rate * exposure, 1.3, shape), "2026-07-10T20:10:00", exposure)) for i in range(4)]
    flats = [(f"flat-{i}.fits", encode(bias + dark_rate * exposure + 22000 * flat_map + rng.normal(0, 4, shape), "2026-07-10T20:20:00", exposure)) for i in range(4)]
    science = []
    for night, target_flux in enumerate([6000, 6200, 9800, 5900, 10100, 6100]):
        raw = bias + dark_rate * exposure + crowded_scene(target_flux, rng) * flat_map + rng.normal(0, 2.5, shape)
        raw[3, 4] = np.nan
        raw[15 + night, 18] = 50000  # isolated hot/cosmic-like pixel
        science.append((f"crowded-night-{night}.fits", encode(raw, f"2026-07-{11 + night:02d}T04:00:00", exposure)))
    result = run_pipeline(
        science, biases, darks, flats, detection_sigma=5, fwhm=3.6, aperture_radius=5,
        gain=1.4, read_noise=3.8, target_ra=210, target_dec=22,
        observatory_longitude=-70.4, observatory_latitude=-24.6, observatory_height=2600,
    )
    elapsed = time.perf_counter() - started
    print(
        f"STRESS observations={len(result.observations)} "
        f"sources={min(item.detected_sources for item in result.observations)}-"
        f"{max(item.detected_sources for item in result.observations)} "
        f"p={result.validation.p_value:.3e} elapsed={elapsed:.2f}s"
    )
    assert len(result.observations) == 6
    assert min(observation.detected_sources for observation in result.observations) >= 45
    assert all(observation.target_flux_error and observation.target_flux_error > 0 for observation in result.observations)
    assert all(observation.time.bjd_tdb for observation in result.observations)
    assert result.validation.independently_supported
    assert result.validation.p_value is not None and result.validation.p_value < 0.01
    assert elapsed < 30
