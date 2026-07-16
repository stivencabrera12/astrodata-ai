# AstroData AI — Judges' Quick Guide

## Recommended path (under 3 minutes)

1. Start the project with `docker compose up --build`.
2. Open `http://localhost:5173`.
3. Enable **Scientific** mode in the top navigation.
4. Select **Analyze my observations**.
5. Upload `datos_prueba/observacion_estrella_2026.json`.
6. Review the Lomb–Scargle/BLS comparison and the phase-folded curve.
7. Download the reproducible scientific report.
8. Open the GPT-5.6 copilot explanation and the professional FITS laboratory.

## Expected blind-test result

The file contains unlabeled synthetic photometry. It does not tell the application what phenomenon or period was injected.

- Selected method: Box Least Squares
- Recovered period: approximately 2.7476 days
- Hidden injected period: 2.75 days
- Transit depth: approximately 2.27%
- Observed events: 7
- Automated disposition: transit-like candidate

Lomb–Scargle finds the half-period harmonic near 1.38 days. AstroData records this disagreement and selects BLS because it models transit-shaped dips.

## GPT-5.6 integration

Astropy, NumPy, Photutils, SciPy, Pandas, and Scikit-learn calculate the scientific evidence. GPT-5.6 receives a controlled summary through the OpenAI Responses API and returns a structured, level-appropriate explanation. Raw files and complete time series are not sent to the language model.

Without an API key, every scientific calculation remains available and the application falls back to a local explanatory response. To test GPT-5.6, configure `OPENAI_API_KEY` in the backend environment.

## Verification

```bash
python -m pytest -q
cd frontend
npm install
npm test
npm run build
```

Validated before packaging: 19 backend tests and 5 frontend tests passed.

## Scientific limitation

AstroData identifies and vets candidates. It does not confirm planets. Confirmation requires compatible instrumental calibration, alternate detrending, centroid analysis, contamination checks, catalog context, independent observations, and expert review.

