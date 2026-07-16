import hashlib
import io
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from astropy import units as u
from astropy.coordinates import EarthLocation, SkyCoord
from astropy.io import fits
from astropy.stats import SigmaClip, sigma_clipped_stats
from astropy.time import Time, TimeDelta
from astropy.wcs import WCS
from astropy.wcs.utils import proj_plane_pixel_scales
from photutils.aperture import ApertureStats, CircularAnnulus, CircularAperture, aperture_photometry
from photutils.detection import DAOStarFinder
from photutils.utils import calc_total_error
from scipy.stats import chi2

from .fits_models import (
    CalibrationSummary, CatalogSummary, FitsInspection, FitsPipelineResult, HDUInfo,
    IndependentValidation, ObservationPhotometry, SourceMeasurement, TimeSummary, WCSSummary,
)


SAFE_HEADER_KEYS = {
    "SIMPLE", "XTENSION", "BITPIX", "NAXIS", "NAXIS1", "NAXIS2", "EXTNAME", "BUNIT",
    "DATE-OBS", "MJD-OBS", "EXPTIME", "EXPOSURE", "FILTER", "OBJECT", "TELESCOP", "INSTRUME",
    "OBSERVER", "GAIN", "RDNOISE", "SATURATE", "CTYPE1", "CTYPE2", "CRPIX1", "CRPIX2",
    "CRVAL1", "CRVAL2", "CDELT1", "CDELT2", "CD1_1", "CD1_2", "CD2_1", "CD2_2",
    "RA", "DEC", "OBJCTRA", "OBJCTDEC", "SITELAT", "SITELONG", "SITEALT",
    "OBSGEO-L", "OBSGEO-B", "OBSGEO-H",
}


@dataclass
class Frame:
    filename: str
    image: np.ndarray
    header: fits.Header


def _safe_header(header: fits.Header) -> dict[str, str | int | float | bool | None]:
    result: dict[str, str | int | float | bool | None] = {}
    for key in SAFE_HEADER_KEYS:
        if key in header:
            value = header[key]
            result[key] = value if isinstance(value, (str, int, float, bool)) or value is None else str(value)
    return dict(sorted(result.items()))


def inspect_fits(filename: str, content: bytes) -> FitsInspection:
    if not content:
        raise ValueError("El archivo FITS está vacío")
    hdus: list[HDUInfo] = []
    try:
        with fits.open(io.BytesIO(content), memmap=False, checksum=True) as opened:
            for index, hdu in enumerate(opened):
                data = hdu.data
                shape = list(data.shape) if data is not None else None
                dtype = str(data.dtype) if data is not None else None
                try:
                    wcs = WCS(hdu.header)
                    has_wcs = bool(wcs.has_celestial)
                except Exception:
                    has_wcs = False
                kind = "image" if data is not None and np.asarray(data).ndim >= 2 else "table" if hasattr(hdu, "columns") else "empty"
                hdus.append(HDUInfo(index=index, name=hdu.name or f"HDU {index}", kind=kind, shape=shape, dtype=dtype, header=_safe_header(hdu.header), has_celestial_wcs=has_wcs))
    except OSError as exc:
        raise ValueError("El contenido no es un FITS válido") from exc
    return FitsInspection(filename=filename, sha256=hashlib.sha256(content).hexdigest(), hdu_count=len(hdus), hdus=hdus)


def _load_frame(filename: str, content: bytes, hdu_index: int) -> Frame:
    try:
        with fits.open(io.BytesIO(content), memmap=False, checksum=True) as opened:
            if hdu_index < 0 or hdu_index >= len(opened):
                raise ValueError(f"El HDU {hdu_index} no existe en {filename}")
            data = opened[hdu_index].data
            if data is None or np.asarray(data).ndim < 2:
                raise ValueError(f"El HDU {hdu_index} de {filename} no contiene una imagen 2D")
            image = np.asarray(data, dtype=float)
            if image.ndim > 2:
                image = image.reshape((-1, *image.shape[-2:]))[0]
            return Frame(filename=filename, image=image.copy(), header=opened[hdu_index].header.copy())
    except OSError as exc:
        raise ValueError(f"{filename} no es un FITS válido") from exc


def _ensure_shapes(frames: list[Frame], expected: tuple[int, int], label: str) -> None:
    incompatible = [frame.filename for frame in frames if frame.image.shape != expected]
    if incompatible:
        raise ValueError(f"Los {label} deben tener forma {expected}; incompatibles: {', '.join(incompatible)}")


def _master(frames: list[Frame], shape: tuple[int, int]) -> tuple[np.ndarray | None, np.ndarray | None]:
    if not frames:
        return None, None
    _ensure_shapes(frames, shape, "frames de calibración")
    stack = np.stack([frame.image for frame in frames])
    master = np.nanmedian(stack, axis=0)
    if len(frames) > 1:
        error = np.nanstd(stack, axis=0, ddof=1) / math.sqrt(len(frames))
    else:
        error = np.zeros(shape, dtype=float)
    return master, error


def _exposure(header: fits.Header, fallback: float) -> float:
    for key in ("EXPTIME", "EXPOSURE"):
        if key in header:
            try:
                return max(float(header[key]), 1e-9)
            except (TypeError, ValueError):
                pass
    return fallback


def _calibrate(
    science: Frame, biases: list[Frame], darks: list[Frame], flats: list[Frame],
    gain: float, read_noise: float,
) -> tuple[np.ndarray, np.ndarray, CalibrationSummary]:
    shape = science.image.shape
    _ensure_shapes([*biases, *darks, *flats], shape, "frames de calibración")
    master_bias, bias_error = _master(biases, shape)
    bias = master_bias if master_bias is not None else np.zeros(shape)
    dark_inputs = [Frame(frame.filename, frame.image - bias, frame.header) for frame in darks]
    master_dark, dark_error = _master(dark_inputs, shape)
    science_exp = _exposure(science.header, 1.0)
    dark_exp = float(np.median([_exposure(frame.header, science_exp) for frame in darks])) if darks else None
    dark_scale = science_exp / dark_exp if master_dark is not None and dark_exp else 0.0
    dark_component = master_dark * dark_scale if master_dark is not None else np.zeros(shape)
    flat_inputs = []
    for frame in flats:
        flat_exp = _exposure(frame.header, science_exp)
        flat_dark = master_dark * (flat_exp / dark_exp) if master_dark is not None and dark_exp else 0.0
        flat_inputs.append(Frame(frame.filename, frame.image - bias - flat_dark, frame.header))
    master_flat, flat_error = _master(flat_inputs, shape)
    if master_flat is not None:
        normalization = float(np.nanmedian(master_flat[np.isfinite(master_flat) & (master_flat > 0)]))
        if not np.isfinite(normalization) or normalization <= 0:
            raise ValueError("El master flat no tiene una normalización positiva")
        normalized_flat = master_flat / normalization
        normalized_flat = np.where(normalized_flat > 0.05, normalized_flat, np.nan)
    else:
        normalized_flat = np.ones(shape)
        normalization = 1.0
    numerator = science.image - bias - dark_component
    calibrated = numerator / normalized_flat
    variance = np.maximum(np.abs(numerator) * gain, 0) / (gain**2) + (read_noise / gain) ** 2
    if bias_error is not None:
        variance += bias_error**2
    if dark_error is not None:
        variance += (dark_error * dark_scale) ** 2
    if flat_error is not None and master_flat is not None:
        relative_flat_error = flat_error / max(normalization, 1e-12)
        variance = variance / normalized_flat**2 + (numerator * relative_flat_error / normalized_flat**2) ** 2
    error = np.sqrt(np.maximum(variance, 0))
    bad = ~np.isfinite(calibrated) | ~np.isfinite(error)
    calibrated[bad] = np.nan
    error[bad] = np.nan
    steps = ["Lectura del HDU sin modificar el archivo original"]
    steps.append("Master bias mediano sustraído" if biases else "Bias no suministrado; no aplicado")
    steps.append("Master dark escalado por exposición y sustraído" if darks else "Dark no suministrado; no aplicado")
    steps.append("Master flat normalizado y dividido" if flats else "Flat no suministrado; no aplicado")
    steps.append("Incertidumbre: Poisson + read noise + errores de masters")
    return calibrated, error, CalibrationSummary(
        bias_frames=len(biases), dark_frames=len(darks), flat_frames=len(flats),
        bias_applied=bool(biases), dark_applied=bool(darks), flat_applied=bool(flats),
        science_exposure_seconds=science_exp, dark_exposure_seconds=dark_exp,
        gain_electron_per_adu=gain, read_noise_electron=read_noise, steps=steps,
    )


def _wcs_summary(header: fits.Header, shape: tuple[int, int]) -> tuple[WCS | None, WCSSummary]:
    try:
        wcs = WCS(header)
        if not wcs.has_celestial:
            return None, WCSSummary(available=False, valid=False, axes=[], center_ra_deg=None, center_dec_deg=None, pixel_scale_arcsec=None, warning="El encabezado no contiene WCS celeste")
        celestial = wcs.celestial
        center = celestial.pixel_to_world((shape[1] - 1) / 2, (shape[0] - 1) / 2)
        scales = proj_plane_pixel_scales(celestial) * 3600
        return celestial, WCSSummary(available=True, valid=True, axes=list(celestial.world_axis_physical_types or []), center_ra_deg=float(center.ra.deg), center_dec_deg=float(center.dec.deg), pixel_scale_arcsec=float(np.mean(np.abs(scales))), warning=None)
    except Exception as exc:
        return None, WCSSummary(available=True, valid=False, axes=[], center_ra_deg=None, center_dec_deg=None, pixel_scale_arcsec=None, warning=f"WCS inválido: {type(exc).__name__}")


def _parse_coord(value: Any, is_ra: bool) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        try:
            unit = (u.hourangle, u.deg) if is_ra else (u.deg, u.deg)
            coord = SkyCoord(value, "0d", unit=unit) if is_ra else SkyCoord("0h", value, unit=(u.hourangle, u.deg))
            return float(coord.ra.deg if is_ra else coord.dec.deg)
        except Exception:
            return None


def _location(header: fits.Header, longitude: float | None, latitude: float | None, height: float | None) -> tuple[EarthLocation | None, str | None]:
    if longitude is not None and latitude is not None:
        return EarthLocation.from_geodetic(longitude * u.deg, latitude * u.deg, (height or 0) * u.m), "parámetros del usuario"
    lon = header.get("OBSGEO-L", header.get("SITELONG"))
    lat = header.get("OBSGEO-B", header.get("SITELAT"))
    alt = header.get("OBSGEO-H", header.get("SITEALT", 0))
    try:
        if lon is not None and lat is not None:
            return EarthLocation.from_geodetic(float(lon) * u.deg, float(lat) * u.deg, float(alt) * u.m), "encabezado FITS"
    except (TypeError, ValueError):
        pass
    return None, None


def _time_summary(header: fits.Header, exposure: float, target: SkyCoord | None, location: EarthLocation | None, location_source: str | None) -> TimeSummary:
    value = header.get("DATE-OBS")
    time_format = None
    if value is None and "MJD-OBS" in header:
        value, time_format = header["MJD-OBS"], "mjd"
    if value is None:
        return TimeSummary(date_obs_utc=None, midpoint_jd_utc=None, bjd_tdb=None, barycentric_correction_seconds=None, observatory_source=location_source, warning="Falta DATE-OBS o MJD-OBS")
    try:
        observed = Time(value, format=time_format, scale="utc", location=location)
        midpoint = observed + TimeDelta(exposure / 2, format="sec")
        if target is not None and location is not None:
            correction = midpoint.light_travel_time(target, kind="barycentric")
            bjd = midpoint.tdb + correction
            return TimeSummary(date_obs_utc=observed.utc.isot, midpoint_jd_utc=float(midpoint.utc.jd), bjd_tdb=float(bjd.jd), barycentric_correction_seconds=float(correction.to_value(u.s)), observatory_source=location_source, warning=None)
        return TimeSummary(date_obs_utc=observed.utc.isot, midpoint_jd_utc=float(midpoint.utc.jd), bjd_tdb=None, barycentric_correction_seconds=None, observatory_source=location_source, warning="BJD-TDB requiere coordenadas del objetivo y ubicación del observatorio")
    except Exception as exc:
        return TimeSummary(date_obs_utc=str(value), midpoint_jd_utc=None, bjd_tdb=None, barycentric_correction_seconds=None, observatory_source=location_source, warning=f"Tiempo inválido: {type(exc).__name__}")


def _preview(image: np.ndarray, size: int = 128) -> list[list[float]]:
    finite = image[np.isfinite(image)]
    if not finite.size:
        return []
    low, high = np.percentile(finite, [1, 99.5])
    scaled = np.arcsinh(np.clip((image - low) / max(high - low, 1e-12), 0, 1) * 10) / np.arcsinh(10)
    step = max(1, math.ceil(max(image.shape) / size))
    sampled = np.nan_to_num(scaled[::step, ::step], nan=0.0)
    return np.round(sampled, 4).tolist()


def _target_coord(header: fits.Header, target_ra: float | None, target_dec: float | None) -> SkyCoord | None:
    ra = target_ra if target_ra is not None else _parse_coord(header.get("RA", header.get("OBJCTRA")), True)
    dec = target_dec if target_dec is not None else _parse_coord(header.get("DEC", header.get("OBJCTDEC")), False)
    if ra is None or dec is None:
        return None
    return SkyCoord(ra=ra * u.deg, dec=dec * u.deg, frame="icrs")


def _photometry(
    image: np.ndarray, error: np.ndarray, header: fits.Header, wcs: WCS | None,
    detection_sigma: float, fwhm: float, aperture_radius: float, gain: float,
) -> tuple[list[SourceMeasurement], float, float]:
    finite = np.isfinite(image)
    if finite.sum() < 20:
        raise ValueError("La imagen calibrada no contiene suficientes píxeles válidos")
    mean, median, std = sigma_clipped_stats(image, mask=~finite, sigma=3.0, maxiters=8)
    background_subtracted = image - median
    finder = DAOStarFinder(fwhm=fwhm, threshold=detection_sigma * max(float(std), 1e-9), exclude_border=True)
    found = finder(background_subtracted, mask=~finite)
    if found is None or len(found) == 0:
        return [], float(median), float(std)
    order = np.argsort(np.asarray(found["flux"], dtype=float))[::-1][:500]
    found = found[order]
    positions = np.column_stack((np.asarray(found["xcentroid"], dtype=float), np.asarray(found["ycentroid"], dtype=float)))
    aperture = CircularAperture(positions, r=aperture_radius)
    annulus = CircularAnnulus(positions, r_in=aperture_radius * 1.6, r_out=aperture_radius * 2.4)
    sigma_clip = SigmaClip(sigma=3.0, maxiters=8)
    local_stats = ApertureStats(image, annulus, sigma_clip=sigma_clip)
    local_background = np.nan_to_num(np.asarray(local_stats.median, dtype=float), nan=float(median))
    total_error = calc_total_error(np.maximum(background_subtracted, 0), np.nan_to_num(error, nan=float(std)), effective_gain=max(gain, 1e-9))
    table = aperture_photometry(image, aperture, error=total_error, mask=~finite, method="exact")
    area = np.asarray(aperture.area_overlap(image, mask=~finite), dtype=float)
    flux = np.asarray(table["aperture_sum"], dtype=float) - local_background * area
    flux_error = np.asarray(table["aperture_sum_err"], dtype=float)
    sky = wcs.pixel_to_world(positions[:, 0], positions[:, 1]) if wcs is not None else None
    saturation = float(header.get("SATURATE", np.nanmax(image) * 0.98))
    measurements: list[SourceMeasurement] = []
    for index, row in enumerate(found):
        source_flux = float(flux[index])
        source_error = max(float(flux_error[index]), 1e-12)
        magnitude = float(-2.5 * np.log10(source_flux)) if source_flux > 0 else None
        magnitude_error = float(2.5 / np.log(10) * source_error / source_flux) if source_flux > 0 else None
        peak = float(row["peak"])
        measurements.append(SourceMeasurement(
            id=index + 1, x=float(positions[index, 0]), y=float(positions[index, 1]),
            ra_deg=float(sky[index].ra.deg) if sky is not None else None,
            dec_deg=float(sky[index].dec.deg) if sky is not None else None,
            peak=peak, flux=source_flux, flux_error=source_error, snr=float(source_flux / source_error),
            instrumental_magnitude=magnitude, magnitude_error=magnitude_error,
            local_background=float(local_background[index]), sharpness=float(row["sharpness"]) if "sharpness" in found.colnames else None,
            roundness=float(row["roundness1"]) if "roundness1" in found.colnames else None,
            saturated=bool(peak >= saturation),
        ))
    return measurements, float(median), float(std)


def _choose_target(sources: list[SourceMeasurement], shape: tuple[int, int], target: SkyCoord | None) -> SourceMeasurement | None:
    usable = [source for source in sources if source.flux > 0 and not source.saturated]
    if not usable:
        return None
    if target is not None and all(source.ra_deg is not None for source in usable):
        return min(usable, key=lambda source: target.separation(SkyCoord(source.ra_deg * u.deg, source.dec_deg * u.deg)).arcsec)
    center_x, center_y = shape[1] / 2, shape[0] / 2
    near_center = sorted(usable, key=lambda source: (source.x - center_x) ** 2 + (source.y - center_y) ** 2)
    return near_center[0] if near_center else max(usable, key=lambda source: source.flux)


def _differential(target: SourceMeasurement | None, sources: list[SourceMeasurement]) -> tuple[list[int], float | None, float | None]:
    if target is None:
        return [], None, None
    references = sorted([source for source in sources if source.id != target.id and source.flux > 0 and source.snr >= 10 and not source.saturated], key=lambda source: source.snr, reverse=True)[:5]
    if not references:
        return [], None, None
    reference_flux = float(np.sum([source.flux for source in references]))
    reference_error = float(np.sqrt(np.sum([source.flux_error**2 for source in references])))
    differential = float(-2.5 * np.log10(target.flux / reference_flux))
    uncertainty = float(2.5 / np.log(10) * np.sqrt((target.flux_error / target.flux) ** 2 + (reference_error / reference_flux) ** 2))
    return [source.id for source in references], differential, uncertainty


def _query_catalog(provider: str, wcs_summary: WCSSummary, radius_arcmin: float) -> tuple[Any, CatalogSummary]:
    if provider == "none":
        return None, CatalogSummary(provider="none", queried=False, available=False, objects_returned=0, matches=0, message="Consulta desactivada")
    if not wcs_summary.valid or wcs_summary.center_ra_deg is None or wcs_summary.center_dec_deg is None:
        return None, CatalogSummary(provider=provider, queried=False, available=False, objects_returned=0, matches=0, message="El catálogo requiere WCS válido")
    center = SkyCoord(wcs_summary.center_ra_deg * u.deg, wcs_summary.center_dec_deg * u.deg)
    try:
        if provider == "gaia":
            from astroquery.gaia import Gaia
            Gaia.ROW_LIMIT = 500
            table = Gaia.cone_search_async(center, radius=radius_arcmin * u.arcmin, columns=["source_id", "ra", "dec", "phot_g_mean_mag"]).get_results()
        elif provider == "simbad":
            from astroquery.simbad import Simbad
            service = Simbad()
            service.ROW_LIMIT = 500
            table = service.query_region(center, radius=radius_arcmin * u.arcmin)
        else:
            raise ValueError("Proveedor de catálogo no válido")
        count = len(table) if table is not None else 0
        return table, CatalogSummary(provider=provider, queried=True, available=True, objects_returned=count, matches=0, message=f"Consulta {provider.upper()} completada")
    except Exception as exc:
        return None, CatalogSummary(provider=provider, queried=True, available=False, objects_returned=0, matches=0, message=f"Catálogo no disponible: {type(exc).__name__}")


def _crossmatch(sources: list[SourceMeasurement], table: Any, provider: str, max_arcsec: float = 2.0) -> int:
    candidates = [source for source in sources if source.ra_deg is not None and source.dec_deg is not None]
    if table is None or not candidates or len(table) == 0:
        return 0
    if provider == "gaia":
        catalog_coords = SkyCoord(np.asarray(table["ra"], dtype=float) * u.deg, np.asarray(table["dec"], dtype=float) * u.deg)
        identifiers = [str(value) for value in table["source_id"]]
        magnitudes = np.asarray(table["phot_g_mean_mag"], dtype=float)
    else:
        ra_name = "ra" if "ra" in table.colnames else "RA"
        dec_name = "dec" if "dec" in table.colnames else "DEC"
        id_name = "main_id" if "main_id" in table.colnames else "MAIN_ID"
        catalog_coords = SkyCoord(np.asarray(table[ra_name], dtype=float) * u.deg, np.asarray(table[dec_name], dtype=float) * u.deg)
        identifiers = [str(value) for value in table[id_name]]
        magnitudes = np.full(len(table), np.nan)
    source_coords = SkyCoord([source.ra_deg for source in candidates] * u.deg, [source.dec_deg for source in candidates] * u.deg)
    indices, separations, _ = source_coords.match_to_catalog_sky(catalog_coords)
    matches = 0
    for source, index, separation in zip(candidates, indices, separations):
        if separation.arcsec <= max_arcsec:
            source.catalog_id = identifiers[int(index)]
            magnitude = float(magnitudes[int(index)])
            source.catalog_magnitude = magnitude if np.isfinite(magnitude) else None
            source.catalog_separation_arcsec = float(separation.arcsec)
            matches += 1
    return matches


def _validate(observations: list[ObservationPhotometry]) -> IndependentValidation:
    target = [observation for observation in observations if observation.target_flux is not None and observation.target_flux_error is not None]
    if len(target) < 2:
        return IndependentValidation(observations=len(observations), target_measurements=len(target), reference_stability_percent=None, target_variability_percent=None, reduced_chi_square=None, p_value=None, independently_supported=False, conclusion="Se requieren al menos dos observaciones válidas para validación independiente")
    fluxes = np.asarray([observation.target_flux for observation in target], dtype=float)
    errors = np.asarray([max(observation.target_flux_error or 0, 1e-12) for observation in target])
    weighted_mean = float(np.average(fluxes, weights=1 / errors**2))
    chi_square = float(np.sum(((fluxes - weighted_mean) / errors) ** 2))
    degrees = len(fluxes) - 1
    reduced = chi_square / degrees
    p_value = float(chi2.sf(chi_square, degrees))
    variability = float(np.std(fluxes, ddof=1) / abs(np.mean(fluxes)) * 100) if len(fluxes) > 1 and np.mean(fluxes) else 0.0
    differential = np.asarray([observation.differential_magnitude for observation in target if observation.differential_magnitude is not None], dtype=float)
    reference_stability = float(np.std(differential, ddof=1) / max(abs(np.mean(differential)), 1e-12) * 100) if len(differential) > 1 else None
    supported = bool(p_value < 0.01 and len(target) >= 3)
    conclusion = "La variación está respaldada por observaciones independientes; aún requiere controles instrumentales y revisión humana" if supported else "La evidencia entre observaciones no alcanza el umbral de validación independiente"
    return IndependentValidation(observations=len(observations), target_measurements=len(target), reference_stability_percent=reference_stability, target_variability_percent=variability, reduced_chi_square=reduced, p_value=p_value, independently_supported=supported, conclusion=conclusion)


def run_pipeline(
    science_files: list[tuple[str, bytes]], bias_files: list[tuple[str, bytes]] | None = None,
    dark_files: list[tuple[str, bytes]] | None = None, flat_files: list[tuple[str, bytes]] | None = None,
    hdu_index: int = 0, detection_sigma: float = 5.0, fwhm: float = 3.0,
    aperture_radius: float = 4.0, gain: float = 1.0, read_noise: float = 5.0,
    target_ra: float | None = None, target_dec: float | None = None,
    observatory_longitude: float | None = None, observatory_latitude: float | None = None,
    observatory_height: float | None = None, catalog_provider: str = "none",
    catalog_radius_arcmin: float = 3.0,
) -> FitsPipelineResult:
    if not science_files:
        raise ValueError("Carga al menos una observación científica FITS")
    if not 2 <= detection_sigma <= 20 or not 0.5 <= fwhm <= 20 or not 1 <= aperture_radius <= 30:
        raise ValueError("Parámetros de detección o apertura fuera de rango")
    sciences = [_load_frame(name, content, hdu_index) for name, content in science_files]
    biases = [_load_frame(name, content, hdu_index) for name, content in (bias_files or [])]
    darks = [_load_frame(name, content, hdu_index) for name, content in (dark_files or [])]
    flats = [_load_frame(name, content, hdu_index) for name, content in (flat_files or [])]
    shape = sciences[0].image.shape
    _ensure_shapes(sciences, shape, "observaciones científicas")
    first_wcs, wcs_summary = _wcs_summary(sciences[0].header, shape)
    target = _target_coord(sciences[0].header, target_ra, target_dec)
    location, location_source = _location(sciences[0].header, observatory_longitude, observatory_latitude, observatory_height)
    catalog_table, catalog_summary = _query_catalog(catalog_provider, wcs_summary, catalog_radius_arcmin)
    observations: list[ObservationPhotometry] = []
    calibration_summary: CalibrationSummary | None = None
    warnings: list[str] = []
    for science in sciences:
        calibrated, uncertainty, calibration = _calibrate(science, biases, darks, flats, gain, read_noise)
        calibration_summary = calibration
        frame_wcs, _ = _wcs_summary(science.header, shape)
        sources, background, background_rms = _photometry(calibrated, uncertainty, science.header, frame_wcs, detection_sigma, fwhm, aperture_radius, gain)
        catalog_summary.matches += _crossmatch(sources, catalog_table, catalog_provider)
        selected = _choose_target(sources, shape, target)
        reference_ids, differential, differential_error = _differential(selected, sources)
        time = _time_summary(science.header, calibration.science_exposure_seconds, target, location, location_source)
        if time.warning:
            warnings.append(f"{science.filename}: {time.warning}")
        observations.append(ObservationPhotometry(
            filename=science.filename, hdu_index=hdu_index, shape=list(shape), background_median=background,
            background_rms=background_rms, detected_sources=len(sources), target_source_id=selected.id if selected else None,
            target_flux=selected.flux if selected else None, target_flux_error=selected.flux_error if selected else None,
            differential_magnitude=differential, differential_magnitude_error=differential_error,
            reference_source_ids=reference_ids, time=time, sources=sources, preview=_preview(calibrated),
        ))
    assert calibration_summary is not None
    if not calibration_summary.bias_applied or not calibration_summary.dark_applied or not calibration_summary.flat_applied:
        warnings.append("La reducción no incluye los tres tipos de calibración; interpreta la fotometría con precaución")
    if not wcs_summary.valid:
        warnings.append(wcs_summary.warning or "WCS no disponible")
    validation = _validate(observations)
    methodology = [
        "Combinación mediana independiente de bias, dark y flat; dark escalado por exposición",
        "Propagación cuadrática de ruido Poisson, lectura y masters de calibración",
        "Fondo sigma-clipped; detección DAOStarFinder sobre imagen sustraída",
        "Fotometría circular exacta con fondo local en anillo e incertidumbre propagada",
        "WCS Astropy para coordenadas ICRS y cruce posicional máximo de 2 arcsec",
        "Tiempo al punto medio y BJD-TDB mediante corrección baricéntrica cuando hay metadatos",
        "Fotometría diferencial con conjunto de hasta cinco referencias no saturadas",
        "Validación entre observaciones mediante chi-cuadrado; evidencia, no declaración de descubrimiento",
    ]
    return FitsPipelineResult(pipeline_version="2.0.0", selected_hdu=hdu_index, calibration=calibration_summary, wcs=wcs_summary, catalog=catalog_summary, observations=observations, validation=validation, warnings=list(dict.fromkeys(warnings)), methodology=methodology)


def pipeline_lesson(language: str):
    from .lessons import LESSONS
    if language not in LESSONS:
        raise ValueError("Idioma disponible: es o en")
    return LESSONS[language]

