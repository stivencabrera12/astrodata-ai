# AstroData AI

> Convierte señales del cielo en evidencia comprensible.

## OpenAI Build Week — English overview

AstroData AI is an educational astronomy laboratory that turns telescope observations into explainable, reproducible evidence. Students, educators, science clubs, and amateur astronomers can analyze tabular light curves or professional FITS image sets without the AI pretending to make a discovery.

### Judge quick test

1. Run `docker compose up --build` and open `http://localhost:5173`.
2. Enable **Scientific** mode.
3. Upload `datos_prueba/observacion_estrella_2026.json`.
4. Inspect the Lomb–Scargle/BLS comparison and phase-folded curve.
5. Download the reproducible Markdown report.

The blind synthetic file contains a hidden 2.75-day transit-like signal. AstroData recovers approximately 2.7476 days with Box Least Squares, records the 1.38-day Lomb–Scargle harmonic, and reports the remaining scientific controls instead of claiming a planet.

### How Codex accelerated the project

Codex was used as the primary engineering collaborator during OpenAI Build Week. It helped translate product requirements into a React/FastAPI architecture, implement and test the FITS and time-series pipelines, build the bilingual experience, diagnose a half-period harmonic in the blind test, add Box Least Squares and false-positive vetting, validate API contracts, and compile the production application.

Key product decisions remained deliberate and human-directed: scientific computation must precede AI interpretation; raw observation files must stay outside the model prompt; uncertainty and limitations must remain visible; and the product must use candidate language instead of unsupported discovery claims.

The required Codex `/feedback` Session ID is supplied separately in the Devpost submission form.

### How GPT-5.6 is integrated

GPT-5.6 is used meaningfully through the OpenAI Responses API. Astropy, NumPy, Pandas, SciPy, Photutils, and Scikit-learn calculate the scientific evidence locally. GPT-5.6 receives only a controlled metric summary and produces a schema-validated explanation containing evidence, interpretation, limitations, next actions, and a scientific disclaimer. Complete FITS files and full time series are not sent to the model.

The local scientific engine remains fully functional without an API key. Configure `OPENAI_API_KEY` and `OPENAI_MODEL=gpt-5.6` in the backend environment to test the GPT-5.6 copilot.

For a concise evaluation path, see [`JUDGES_GUIDE.md`](JUDGES_GUIDE.md).

AstroData AI es un laboratorio web educativo para analizar curvas de luz e imágenes FITS sin prometer falsos descubrimientos. El pipeline calcula estadísticas, calidad, anomalías robustas y períodos candidatos localmente; una capa opcional de OpenAI convierte esos resultados en explicaciones trazables por nivel.

## Por qué puede ganar

- **Problema concreto:** los datos astronómicos abiertos son difíciles de interpretar para estudiantes y aficionados.
- **Ciencia real:** MAD/z-score robusto, Lomb–Scargle, Box Least Squares, control de armónicos, manejo de NaN, hash SHA-256 y lectura FITS con Astropy.
- **IA responsable:** nunca se envía el archivo original; solo resultados resumidos. La respuesta usa Structured Outputs y validación Pydantic.
- **Demo inmediata:** funciona sin cuenta, base de datos ni clave pagada mediante “Abrir misión de ejemplo”.
- **Producto coherente:** una experiencia completa y responsive en vez de pantallas sin conectar.

## Arquitectura

```text
React + TypeScript + Plotly
          │ REST /api/v1
          ▼
FastAPI ──┬── Astropy / NumPy / Pandas (cálculo local)
          └── OpenAI Responses API (solo contexto resumido, opcional)
```

El MVP prioriza el flujo evaluable de extremo a extremo. La persistencia en memoria permite una demo sin infraestructura; PostgreSQL, usuarios y workers quedan deliberadamente fuera de esta versión corta y están descritos en “Limitaciones”.

Los datos sintéticos se regeneran con `py -3 sample-data/generate_samples.py`; incluye curva de luz, catálogo JSON e imagen FITS CC0.

## Inicio rápido

### Desarrollo local

Requisitos: Python 3.12+, Node 20+.

```bash
cp .env.example .env
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --reload
```

En otra terminal:

```bash
cd frontend
npm install
npm run dev
```

Abre `http://localhost:5173`. API: `http://localhost:8000/docs`. Salud: `http://localhost:8000/health`.

### Docker

```bash
cp .env.example .env
docker compose up --build
```

## OpenAI

La clave es opcional y solo vive en el backend:

```env
OPENAI_API_KEY=<tu-clave-opcional>
OPENAI_MODEL=gpt-5.6
OPENAI_REASONING_EFFORT=medium
OPENAI_MAX_OUTPUT_TOKENS=1200
```

El modelo no está fijado en código. El backend usa `client.responses.parse(...)` con `AIInsight`, siguiendo la recomendación oficial de Structured Outputs con esquemas nativos de Pydantic. Sin clave, se genera una interpretación educativa local claramente etiquetada como “motor local”. Nunca se suben FITS ni tablas completas a OpenAI.

También puedes pulsar **CONFIGURAR IA** en la barra superior. En desarrollo permite introducir la clave para la sesión actual, elegir el modelo y comprobar la conexión. La clave se conserva únicamente en memoria, nunca se devuelve al navegador y desaparece al reiniciar el backend. En producción esta configuración desde la interfaz queda bloqueada y debe usarse `OPENAI_API_KEY`.

## Motor científico avanzado

Activa **CIENTÍFICO** antes de cargar un archivo para elegir método y sensibilidad. Están implementados Z-score robusto, Z-score clásico, rango intercuartílico e Isolation Forest. El diagnóstico compara Lomb–Scargle para periodicidad general con Box Least Squares para tránsitos. BLS entrega período, época, duración, profundidad, S/N específico y curva plegada. El sistema controla armónicos, exige al menos tres eventos, coherencia par/impar y ausencia de eclipse secundario fuerte antes de marcar un tránsito como fiable.

## Laboratorio FITS profesional 2.0

En la portada abre **Laboratorio FITS profesional**. Admite múltiples observaciones science y conjuntos bias, dark y flat. Incluye:

- inspección y selección de HDU con encabezados seguros;
- combinación mediana de masters, dark escalado por exposición y flat normalizado;
- propagación de Poisson, ruido de lectura e incertidumbre de calibraciones;
- WCS ICRS y escala de píxel;
- fondo sigma-clipped, DAOStarFinder y fotometría circular con fondo local;
- magnitudes instrumentales, errores, saturación y conjunto de referencias;
- punto medio UTC y BJD-TDB cuando existen objetivo y observatorio;
- cruce opcional de 2 arcsec con Gaia o SIMBAD;
- chi-cuadrado entre observaciones independientes sin declarar descubrimientos;
- módulo metodológico completo en español e inglés.

Pulsa **Abrir demo profesional** para ejecutar tres noches sintéticas con cinco bias, cinco dark y cinco flat. Los archivos CC0 se encuentran en `sample-data/fits-professional`.

Endpoints principales:

```text
POST /api/v1/fits/inspect
POST /api/v1/fits/pipeline
GET  /api/v1/fits/demo-professional
GET  /api/v1/education/fits-pipeline?language=es|en
```

## Formatos y límites

| Formato | Soporte MVP | Tratamiento |
|---|---:|---|
| CSV/TXT/DAT | Sí | Detección de separador y columnas de tiempo/señal |
| JSON | Sí | Lista de registros u objeto con `records` |
| FITS/FIT/FTS | Sí | Primer HDU de imagen; perfil medio reproducible |

Límite por defecto: 25 MB. Los nombres se normalizan con `Path.name`, se verifica extensión, se calcula SHA-256 y se rechazan archivos vacíos o sin datos numéricos suficientes.

## Pruebas

```bash
python -m pytest backend/tests -q
cd frontend
npm run lint
npm run build
```

Las pruebas no realizan llamadas a OpenAI. Cubren salud de la API, formatos rechazados y detección de una anomalía inyectada.

La prueba de estrés FITS usa seis noches de 256×256, 50–51 fuentes por imagen, calibraciones completas, píxeles no finitos y eventos tipo hot/cosmic pixel. Verifica BJD-TDB, fotometría con incertidumbres y validación independiente en menos de 30 segundos.

## Flujo de demo (< 3 minutos)

1. **0:00–0:20 — Problema.** “Miles de estudiantes pueden descargar datos del cielo, pocos pueden interpretarlos.”
2. **0:20–0:40 — Producto.** Abrir AstroData AI y pulsar **Abrir misión de ejemplo**.
3. **0:40–1:20 — Evidencia.** Mostrar la comparación Lomb–Scargle/BLS, el armónico resuelto, la curva plegada y los controles par/impar y eclipse secundario.
4. **1:20–1:45 — Responsabilidad.** Señalar el aviso: candidatos, no descubrimientos; mostrar método auditable.
5. **1:45–2:25 — IA.** Elegir nivel Estudiante, preguntar qué revisar después y mostrar evidencia/limitaciones/acciones.
6. **2:25–2:45 — Datos propios.** Cargar `sample-data/light_curve.csv` y explicar que el archivo se procesa localmente.
7. **2:45–3:00 — Impacto.** “AstroData AI convierte un archivo opaco en una primera investigación reproducible.”

## Uso de Codex y GPT-5.6

Codex se utilizó para convertir los requisitos del reto en arquitectura, implementar el pipeline y la interfaz, diseñar pruebas y verificar el build. Para la entrega de Devpost debe añadirse el Session ID obtenido con `/feedback`.

GPT-5.6 se usa en tiempo de ejecución para transformar resultados científicos ya calculados en explicaciones estructuradas. No calcula las métricas ni decide si existe un descubrimiento. El evaluador puede cambiar `OPENAI_MODEL` por el modelo habilitado sin modificar código.

## Seguridad y rigor científico

- Clave OpenAI exclusivamente en backend y nunca en logs o frontend.
- CORS configurable, límite de tamaño, lista explícita de formatos y cabeceras de seguridad.
- Sin envío de datos crudos al modelo.
- Toda salida usa lenguaje de candidatos y exige validación humana.
- Los datos de muestra son sintéticos y pueden reutilizarse libremente.

## Limitaciones honestas

Esta versión mantiene sesiones y resultados en memoria y no incluye autenticación multiusuario ni una base de datos persistente. La clasificación automática de tránsito no confirma planetas: todavía requiere detrending alternativo, análisis de centroides, control de contaminación, contexto de catálogos y observaciones independientes. La puntuación de calidad describe integridad del archivo, no probabilidad de descubrimiento.

## Próximos pasos

1. Persistencia PostgreSQL con proyectos, miembros y auditoría.
2. Worker Redis para cubos FITS grandes y cancelación de trabajos.
3. Detrending alternativo y comparación de resultados.
4. Pruebas de centroides y contaminación de fuentes vecinas.
5. Evaluación con datasets públicos calibrados, docentes y observadores.

Licencia: MIT. Datos de demostración: sintéticos, generados para este proyecto.
