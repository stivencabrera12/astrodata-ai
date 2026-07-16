import hashlib
import io
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd
from astropy.io import fits
from astropy.timeseries import BoxLeastSquares, LombScargle
from sklearn.ensemble import IsolationForest

from .schemas import AnalysisResult, Anomaly, Diagnostics, Stats

ALLOWED = {".csv", ".txt", ".dat", ".json", ".fits", ".fit", ".fts"}
METHODS = {"robust_zscore", "zscore", "iqr", "isolation_forest"}


def _finite(values: np.ndarray) -> np.ndarray:
    return values[np.isfinite(values)]


def _series_from_table(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, str, str]:
    numeric = frame.select_dtypes(include="number")
    if numeric.empty:
        raise ValueError("El archivo no contiene columnas numéricas analizables")
    names = list(numeric.columns)
    time = next((c for c in names if any(k in c.lower() for k in ("time", "jd", "fecha", "day"))), None)
    signal = next((c for c in names if any(k in c.lower() for k in ("flux", "mag", "brightness", "intensity", "brillo")) and c != time), None)
    signal = signal or next((c for c in names if c != time), names[0])
    x = numeric[time].to_numpy(float) if time else np.arange(len(numeric), dtype=float)
    uncertainty = next((c for c in names if c not in {time, signal} and any(k in c.lower() for k in ("uncert", "error", "sigma", "err"))), None)
    dy = numeric[uncertainty].to_numpy(float) if uncertainty else None
    return x, numeric[signal].to_numpy(float), dy, time or "muestra", signal


def _read(name: str, data: bytes) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, list[str], str, str, str]:
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED:
        raise ValueError(f"Formato {suffix or 'desconocido'} no permitido")
    if suffix in {".fits", ".fit", ".fts"}:
        with fits.open(io.BytesIO(data), memmap=False) as hdus:
            image = next((np.asarray(h.data, dtype=float) for h in hdus if h.data is not None and np.asarray(h.data).ndim >= 2), None)
        if image is None:
            raise ValueError("El FITS no contiene una imagen compatible")
        if image.ndim > 2:
            image = image.reshape((-1, *image.shape[-2:]))[0]
        profile = np.nanmean(image, axis=0)
        return np.arange(profile.size, dtype=float), profile, None, ["pixel", "intensidad media"], "pixel", "intensidad", "fits"
    if suffix == ".json":
        payload = json.loads(data.decode("utf-8"))
        records = payload if isinstance(payload, list) else payload.get("records", payload)
        frame = pd.json_normalize(records)
    else:
        text = data.decode("utf-8-sig")
        frame = pd.read_csv(io.StringIO(text), sep=None, engine="python", comment="#")
    x, y, dy, x_label, y_label = _series_from_table(frame)
    return x, y, dy, list(frame.columns), x_label, y_label, "table"


def _detect_anomalies(y: np.ndarray, method: str, threshold: float) -> tuple[np.ndarray, np.ndarray, str]:
    finite_mask = np.isfinite(y)
    values = y[finite_mask]
    if method not in METHODS:
        raise ValueError(f"Método no válido. Usa uno de: {', '.join(sorted(METHODS))}")
    if method == "robust_zscore":
        median = np.median(values)
        mad = np.median(np.abs(values - median))
        scale = 1.4826 * mad or np.std(values) or 1.0
        all_scores = np.abs((y - median) / scale)
        reason = f"Z-score robusto superior a {threshold:g}σ"
    elif method == "zscore":
        scale = np.std(values) or 1.0
        all_scores = np.abs((y - np.mean(values)) / scale)
        reason = f"Z-score clásico superior a {threshold:g}σ"
    elif method == "iqr":
        q1, q3 = np.percentile(values, [25, 75])
        iqr = q3 - q1 or np.std(values) or 1.0
        lower, upper = q1 - threshold * iqr, q3 + threshold * iqr
        all_scores = np.maximum((lower - y) / iqr, (y - upper) / iqr) + threshold
        all_scores = np.maximum(all_scores, 0)
        reason = f"Fuera del rango intercuartílico × {threshold:g}"
    else:
        contamination = min(0.2, max(0.01, 1 / len(values)))
        model = IsolationForest(contamination=contamination, random_state=42, n_estimators=150)
        labels = model.fit_predict(values.reshape(-1, 1))
        raw = -model.score_samples(values.reshape(-1, 1))
        normalized = (raw - raw.min()) / (np.ptp(raw) or 1)
        all_scores = np.full_like(y, np.nan, dtype=float)
        all_scores[finite_mask] = normalized * 10
        selected = np.flatnonzero(finite_mask)[labels == -1]
        return selected, all_scores, "Isolation Forest: patrón poco frecuente"
    selected = np.where(np.isfinite(all_scores) & (all_scores > threshold))[0]
    return selected, all_scores, reason


def _depth_and_error(values: np.ndarray, baseline: float, fallback_error: float) -> tuple[float | None, float | None]:
    if values.size < 2:
        return None, None
    depth = float(baseline - np.median(values))
    scatter = float(1.4826 * np.median(np.abs(values - np.median(values))))
    error = max(scatter / np.sqrt(values.size), fallback_error / np.sqrt(values.size), 1e-12)
    return depth, error


def _transit_search(x: np.ndarray, y: np.ndarray, dy: np.ndarray | None) -> dict[str, object]:
    empty: dict[str, object] = {
        "period": None, "power": None, "duration": None, "epoch": None, "depth": None,
        "depth_error": None, "snr": None, "observed_transits": 0, "odd_depth": None,
        "even_depth": None, "odd_even_sigma": None, "secondary_depth": None,
        "secondary_snr": None, "phase": [], "phase_flux": [], "phase_model": [], "reliable": False,
        "uncertainty_source": "not available", "duty_cycle": None, "in_transit_points": 0,
        "sde": None, "residual_rms": None, "disposition": "insufficient_evidence", "vetting_flags": [],
    }
    if x.size < 30 or np.ptp(x) <= 0 or np.std(y) <= 0:
        return empty
    order = np.argsort(x)
    t, flux = x[order], y[order]
    errors = dy[order] if dy is not None else None
    if errors is not None:
        valid_errors = np.isfinite(errors) & (errors > 0)
        if not np.all(valid_errors):
            replacement = float(np.median(errors[valid_errors])) if np.any(valid_errors) else float(np.std(flux))
            errors = np.where(valid_errors, errors, replacement)
    baseline_flux = float(np.median(flux))
    normalized = flux / baseline_flux if baseline_flux else flux.copy()
    normalized_errors = errors / abs(baseline_flux) if errors is not None and baseline_flux else errors
    uncertainty_source = "file column" if normalized_errors is not None else "robust scatter estimate"
    if normalized_errors is None:
        center = float(np.median(normalized))
        estimated_noise = float(1.4826 * np.median(np.abs(normalized - center)))
        normalized_errors = np.full(normalized.size, max(estimated_noise, float(np.std(normalized)) / 10, 1e-8))
    cadence = max(float(np.median(np.diff(np.unique(t)))), np.finfo(float).eps)
    span = float(np.ptp(t))
    minimum_period = max(10 * cadence, span / 100)
    maximum_period = span / 2
    if minimum_period >= maximum_period:
        return empty
    minimum_duration = max(1.5 * cadence, minimum_period * 0.02)
    maximum_duration = min(minimum_period * 0.45, span / 20)
    if minimum_duration >= maximum_duration:
        return empty
    durations = np.geomspace(minimum_duration, maximum_duration, 12)
    try:
        model = BoxLeastSquares(t, normalized, dy=normalized_errors)
        results = model.autopower(durations, minimum_period=minimum_period, maximum_period=maximum_period, frequency_factor=0.5)
        best = int(np.nanargmax(results.power))
        period = float(results.period[best])
        duration = float(results.duration[best])
        epoch = float(results.transit_time[best])
        depth = float(results.depth[best])
        depth_error = float(results.depth_err[best])
        snr = float(results.depth_snr[best])
        in_transit = model.transit_mask(t, period, duration, epoch)
    except (ValueError, ZeroDivisionError, FloatingPointError, IndexError):
        return empty
    transit_numbers = np.rint((t[in_transit] - epoch) / period).astype(int)
    unique_transits = np.unique(transit_numbers)
    observed_transits = int(unique_transits.size)
    out_flux = normalized[~in_transit]
    out_baseline = float(np.median(out_flux)) if out_flux.size else 1.0
    robust_noise = float(1.4826 * np.median(np.abs(out_flux - out_baseline))) if out_flux.size else float(np.std(normalized))
    robust_noise = max(robust_noise, float(np.median(normalized_errors)) if normalized_errors is not None else 0.0, 1e-12)
    odd_values = normalized[in_transit][np.abs(transit_numbers) % 2 == 1]
    even_values = normalized[in_transit][np.abs(transit_numbers) % 2 == 0]
    odd_depth, odd_error = _depth_and_error(odd_values, out_baseline, robust_noise)
    even_depth, even_error = _depth_and_error(even_values, out_baseline, robust_noise)
    odd_even_sigma = None
    if odd_depth is not None and even_depth is not None and odd_error is not None and even_error is not None:
        odd_even_sigma = float(abs(odd_depth - even_depth) / np.hypot(odd_error, even_error))
    secondary_center = epoch + period / 2
    secondary_phase_distance = np.abs(((t - secondary_center + period / 2) % period) - period / 2)
    secondary_values = normalized[secondary_phase_distance <= duration / 2]
    secondary_depth, secondary_error = _depth_and_error(secondary_values, out_baseline, robust_noise)
    secondary_snr = float(secondary_depth / secondary_error) if secondary_depth is not None and secondary_error else None
    phase = ((t - epoch + period / 2) % period) / period - 0.5
    phase_order = np.argsort(phase)
    phase_sorted = phase[phase_order]
    flux_sorted = normalized[phase_order]
    model_flux = np.where(np.abs(phase_sorted) <= duration / (2 * period), out_baseline - depth, out_baseline)
    duty_cycle = duration / period
    power_center = float(np.nanmedian(results.power))
    power_scale = float(1.4826 * np.nanmedian(np.abs(results.power - power_center)))
    sde = float((results.power[best] - power_center) / max(power_scale, 1e-12))
    fitted_flux = np.asarray(model.model(t, period, duration, epoch), dtype=float)
    residual_rms = float(np.sqrt(np.mean((normalized - fitted_flux) ** 2)))
    vetting_flags: list[str] = ["alternate_detrending_not_tested", "centroid_test_requires_image_data"]
    if snr < 7:
        vetting_flags.append("low_transit_snr")
    if observed_transits < 3:
        vetting_flags.append("fewer_than_three_events")
    if odd_even_sigma is not None and odd_even_sigma >= 3:
        vetting_flags.append("odd_even_depth_mismatch")
    if secondary_snr is not None and secondary_snr >= 5:
        vetting_flags.append("significant_secondary_eclipse")
    if duty_cycle >= 0.2:
        vetting_flags.append("implausibly_long_event")
    if depth >= 0.2:
        vetting_flags.append("deep_eclipse_like_event")
    reliable = bool(
        snr >= 7 and observed_transits >= 3 and 0 < depth < 0.2 and duty_cycle < 0.2
        and (odd_even_sigma is None or odd_even_sigma < 3)
        and (secondary_snr is None or secondary_snr < 5)
    )
    if reliable:
        disposition = "transit_like_candidate"
    elif "odd_even_depth_mismatch" in vetting_flags or "significant_secondary_eclipse" in vetting_flags or "deep_eclipse_like_event" in vetting_flags:
        disposition = "likely_astrophysical_false_positive"
    else:
        disposition = "needs_follow_up"
    return {
        "period": period, "power": float(results.power[best]), "duration": duration, "epoch": epoch,
        "depth": depth, "depth_error": depth_error, "snr": snr, "observed_transits": observed_transits,
        "odd_depth": odd_depth, "even_depth": even_depth, "odd_even_sigma": odd_even_sigma,
        "secondary_depth": secondary_depth, "secondary_snr": secondary_snr,
        "uncertainty_source": uncertainty_source, "duty_cycle": duty_cycle,
        "in_transit_points": int(np.count_nonzero(in_transit)), "sde": sde, "residual_rms": residual_rms,
        "disposition": disposition, "vetting_flags": vetting_flags,
        "phase": [round(float(value), 8) for value in phase_sorted],
        "phase_flux": [round(float(value), 8) for value in flux_sorted],
        "phase_model": [round(float(value), 8) for value in model_flux], "reliable": reliable,
    }


def analyze(name: str, data: bytes, mode: str = "advanced", anomaly_method: str = "robust_zscore", threshold: float = 3.5) -> AnalysisResult:
    if not data:
        raise ValueError("El archivo está vacío")
    if mode not in {"simple", "advanced"}:
        raise ValueError("El modo debe ser simple o advanced")
    if not 0.5 <= threshold <= 10:
        raise ValueError("El umbral debe estar entre 0.5 y 10")
    x, y, dy, columns, x_label, y_label, kind = _read(name, data)
    mask = np.isfinite(x) & np.isfinite(y)
    valid = y[mask]
    valid_x = x[mask]
    valid_dy = dy[mask] if dy is not None and dy.shape == y.shape else None
    if valid.size < 4:
        raise ValueError("Se requieren al menos cuatro valores numéricos válidos")

    anomaly_idx, anomaly_scores, reason = _detect_anomalies(y, anomaly_method, threshold)
    anomalies = [Anomaly(index=int(i), value=float(y[i]), score=round(float(anomaly_scores[i]), 3), reason=reason) for i in anomaly_idx[:50]]
    mean, median, std = float(np.mean(valid)), float(np.median(valid)), float(np.std(valid))
    amplitude = float(np.ptp(valid))
    snr = float(abs(mean) / std) if std else 0.0
    cv = float(std / abs(mean)) if mean else 0.0
    cadence = float(np.median(np.diff(np.sort(valid_x)))) if valid_x.size > 1 else None
    trend = float(np.polyfit(valid_x, valid, 1)[0]) if np.ptp(valid_x) > 0 else 0.0

    period = period_power = false_alarm = None
    reliable = False
    if valid.size >= 12 and np.ptp(valid_x) > 0:
        try:
            baseline = float(np.ptp(valid_x))
            frequency, power = LombScargle(valid_x, valid).autopower(
                minimum_frequency=1 / baseline,
                maximum_frequency=max(2 / baseline, valid.size / (2 * baseline)),
            )
            best = int(np.argmax(power))
            period = round(float(1 / frequency[best]), 6)
            period_power = float(power[best])
            false_alarm = float(LombScargle(valid_x, valid).false_alarm_probability(period_power))
            reliable = bool(false_alarm < 0.05 and period < baseline / 2 and valid.size >= 20)
        except (ValueError, ZeroDivisionError, FloatingPointError):
            pass

    lomb_scargle_period = period
    transit = _transit_search(valid_x, valid, valid_dy) if kind == "table" else _transit_search(np.array([]), np.array([]), None)
    bls_period = transit["period"]
    period_method = "lomb_scargle"
    harmonic_warning = None
    if bls_period is not None and bool(transit["reliable"]):
        period = round(float(bls_period), 6)
        period_power = float(transit["power"] or 0)
        reliable = bool(transit["reliable"])
        period_method = "box_least_squares"
        if lomb_scargle_period:
            ratio = max(period, lomb_scargle_period) / min(period, lomb_scargle_period)
            nearest = round(ratio)
            if nearest in {2, 3, 4} and abs(ratio - nearest) / nearest < 0.04:
                harmonic_warning = f"Lomb–Scargle encontró un armónico ×{nearest}; BLS prioriza el período con forma de tránsito."

    missing = int(y.size - valid.size)
    sample_penalty = 15 if valid.size < 20 else 0
    score = max(0, min(100, round(100 - 100 * missing / y.size - sample_penalty)))
    warnings = ["Los resultados son candidatos y requieren validación científica humana."]
    if missing:
        warnings.append(f"Se ignoraron {missing} valores no finitos.")
    if period and not reliable:
        warnings.append("El período candidato no supera todavía los criterios de fiabilidad.")
    notes = [
        "Las anomalías se calculan localmente y nunca mediante IA generativa.",
        "Lomb–Scargle busca periodicidad general; Box Least Squares modela caídas con forma de tránsito.",
        "Un tránsito fiable exige S/N ≥ 7, tres eventos, profundidad par/impar coherente y sin eclipse secundario fuerte.",
    ]
    return AnalysisResult(
        id=str(uuid4()), filename=Path(name).name, sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data),
        kind=kind, columns=columns, x_label=x_label, y_label=y_label,
        x=[round(float(v), 8) for v in valid_x[:5000]], y=[round(float(v), 8) for v in valid[:5000]],
        stats=Stats(count=int(y.size), valid=int(valid.size), missing=missing, mean=mean, median=median, std=std, minimum=float(np.min(valid)), maximum=float(np.max(valid))),
        anomalies=anomalies, quality_score=score, period_candidate=period, warnings=warnings,
        diagnostics=Diagnostics(
            analysis_mode=mode, anomaly_method=anomaly_method, anomaly_threshold=threshold,
            signal_to_noise=snr, amplitude=amplitude, coefficient_of_variation=cv,
            sampling_cadence=cadence, trend_slope=trend, period_power=period_power,
            false_alarm_probability=false_alarm, period_reliable=reliable, period_method=period_method,
            lomb_scargle_period=round(float(lomb_scargle_period), 6) if lomb_scargle_period else None,
            bls_period=round(float(bls_period), 6) if bls_period else None,
            transit_duration=float(transit["duration"]) if transit["duration"] is not None else None,
            transit_epoch=float(transit["epoch"]) if transit["epoch"] is not None else None,
            transit_depth=float(transit["depth"]) if transit["depth"] is not None else None,
            transit_depth_error=float(transit["depth_error"]) if transit["depth_error"] is not None else None,
            transit_signal_to_noise=float(transit["snr"]) if transit["snr"] is not None else None,
            observed_transits=int(transit["observed_transits"]),
            odd_transit_depth=float(transit["odd_depth"]) if transit["odd_depth"] is not None else None,
            even_transit_depth=float(transit["even_depth"]) if transit["even_depth"] is not None else None,
            odd_even_difference_sigma=float(transit["odd_even_sigma"]) if transit["odd_even_sigma"] is not None else None,
            secondary_eclipse_depth=float(transit["secondary_depth"]) if transit["secondary_depth"] is not None else None,
            secondary_eclipse_snr=float(transit["secondary_snr"]) if transit["secondary_snr"] is not None else None,
            harmonic_warning=harmonic_warning, uncertainty_source=str(transit["uncertainty_source"]),
            baseline_duration=float(np.ptp(valid_x)),
            transit_duty_cycle=float(transit["duty_cycle"]) if transit["duty_cycle"] is not None else None,
            in_transit_points=int(transit["in_transit_points"]),
            bls_signal_detection_efficiency=float(transit["sde"]) if transit["sde"] is not None else None,
            residual_rms=float(transit["residual_rms"]) if transit["residual_rms"] is not None else None,
            candidate_disposition=str(transit["disposition"]), vetting_flags=list(transit["vetting_flags"]),
            phase=transit["phase"], phase_flux=transit["phase_flux"],
            phase_model=transit["phase_model"], method_notes=notes,
        ),
    )
