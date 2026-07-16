import json

from openai import OpenAI

from .config import get_settings
from .schemas import AIInsight, AnalysisResult

SYSTEM = """Eres AstroData AI, un copiloto educativo de astronomía.
Usa únicamente el contexto científico calculado que proporciona la aplicación.
Distingue hechos calculados, interpretación, hipótesis y limitaciones.
Nunca declares un descubrimiento: usa 'candidato' y exige validación humana.
Si falta evidencia, indícalo. No inventes mediciones, objetos ni coordenadas.
Adapta el vocabulario al nivel solicitado y cita valores concretos del contexto."""


def local_insight(result: AnalysisResult) -> AIInsight:
    diagnostics = result.diagnostics
    period_evidence = []
    if result.period_candidate is not None:
        reliability = "supera" if diagnostics.period_reliable else "no supera"
        period_evidence.append(f"Período candidato: {result.period_candidate} por {diagnostics.period_method}; {reliability} los controles mínimos de fiabilidad")
    if diagnostics.transit_depth is not None:
        period_evidence.append(
            f"Profundidad {diagnostics.transit_depth * 100:.3g}%; duración {diagnostics.transit_duration:.4g}; "
            f"S/N de tránsito {diagnostics.transit_signal_to_noise:.3g}; {diagnostics.observed_transits} eventos"
        )
    return AIInsight(
        title="Lectura científica preliminar",
        summary=(
            f"Se analizaron {result.stats.valid} mediciones válidas con calidad {result.quality_score}/100. "
            f"El método {diagnostics.anomaly_method} marcó {len(result.anomalies)} anomalías candidatas."
        ),
        evidence=[
            f"Media {result.stats.mean:.4g}; mediana {result.stats.median:.4g}; desviación {result.stats.std:.4g}",
            f"Señal/ruido estimada: {diagnostics.signal_to_noise:.4g}; amplitud: {diagnostics.amplitude:.4g}",
            *period_evidence,
        ],
        limitations=[
            "El análisis estadístico no confirma la naturaleza física de la señal.",
            "No se realizó calibración instrumental ni contraste con catálogos externos.",
        ],
        recommended_actions=[
            "Revisar visualmente los puntos marcados.",
            "Comparar con una observación independiente.",
            "Documentar instrumento, filtros y condiciones de captura.",
        ],
        confidence=0.72 if result.quality_score > 70 else 0.5,
        disclaimer="Resultado educativo preliminar; requiere validación por una persona experta.",
        source="motor científico local",
    )


def explain(result: AnalysisResult, question: str | None = None, level: str = "student") -> AIInsight:
    settings = get_settings()
    if not settings.openai_api_key:
        insight = local_insight(result)
        if question:
            insight.summary += f" Para «{question}», los datos disponibles solo permiten esta interpretación preliminar."
        return insight
    client = OpenAI(api_key=settings.openai_api_key, timeout=settings.openai_timeout_seconds, max_retries=settings.openai_max_retries)
    safe_context = result.model_dump(exclude={
        "x": True, "y": True,
        "diagnostics": {"phase": True, "phase_flux": True, "phase_model": True},
    })
    response = client.responses.parse(
        model=settings.openai_model,
        instructions=SYSTEM,
        input=f"Nivel: {level}. Pregunta: {question or 'Resume el análisis'}. Contexto JSON: {json.dumps(safe_context, ensure_ascii=False)}",
        text_format=AIInsight,
        max_output_tokens=settings.openai_max_output_tokens,
    )
    parsed = response.output_parsed
    if parsed is None:
        raise RuntimeError("La IA no devolvió una respuesta estructurada")
    parsed.source = f"OpenAI · {settings.openai_model}"
    return parsed
