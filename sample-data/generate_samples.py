"""Regenera los datasets sintéticos y libres usados en la demo."""
from pathlib import Path
import json
import numpy as np
from astropy.io import fits

ROOT = Path(__file__).parent
rng = np.random.default_rng(42)
time = np.arange(0, 36, dtype=float)
flux = 1 + 0.02 * np.sin(2 * np.pi * time / 9) + rng.normal(0, 0.002, time.size)
flux[13] -= 0.25
flux[30] += 0.28
np.savetxt(ROOT / "light_curve.csv", np.column_stack((time, flux)), delimiter=",", header="time,flux", comments="", fmt="%.6f")

catalog = [{"candidate_id": f"SYN-{i:03d}", "ra_deg": 120 + i * 0.01, "dec_deg": -32 + i * 0.008, "flux": round(float(v), 6)} for i, v in enumerate(flux[:12])]
(ROOT / "catalog.json").write_text(json.dumps(catalog, indent=2), encoding="utf-8")

y, x = np.mgrid[:96, :96]
image = rng.normal(100, 3, (96, 96))
for cx, cy, amplitude, sigma in [(24, 30, 180, 2.2), (68, 53, 260, 3), (45, 78, 130, 2.5)]:
    image += amplitude * np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * sigma**2))
hdu = fits.PrimaryHDU(image.astype("float32"))
hdu.header["ORIGIN"] = "AstroData AI synthetic demo"
hdu.header["LICENSE"] = "CC0"
hdu.writeto(ROOT / "synthetic_sky.fits", overwrite=True)

# Professional CCD reduction set: five calibration frames and three independent nights.
PRO = ROOT / "fits-professional"
PRO.mkdir(exist_ok=True)
shape = (96, 96)
yy, xx = np.mgrid[:shape[0], :shape[1]]
bias_level, dark_rate, exposure = 100.0, 0.3, 30.0
flat_response = 0.88 + 0.22 * xx / shape[1] + 0.04 * yy / shape[0]

def write_frame(path: Path, data: np.ndarray, date_obs: str, exptime: float = exposure):
    header = fits.Header()
    header["EXPTIME"] = exptime
    header["DATE-OBS"] = date_obs
    header["GAIN"] = 1.7
    header["RDNOISE"] = 4.2
    header["SATURATE"] = 60000
    header["CRPIX1"] = shape[1] / 2 + 1
    header["CRPIX2"] = shape[0] / 2 + 1
    header["CRVAL1"] = 120.0
    header["CRVAL2"] = -30.0
    header["CTYPE1"] = "RA---TAN"
    header["CTYPE2"] = "DEC--TAN"
    header["CD1_1"] = -0.0002777778
    header["CD1_2"] = 0.0
    header["CD2_1"] = 0.0
    header["CD2_2"] = 0.0002777778
    header["ORIGIN"] = "AstroData AI synthetic CC0"
    fits.PrimaryHDU(data.astype("float32"), header=header).writeto(path, overwrite=True)

for index in range(5):
    write_frame(PRO / f"bias-{index}.fits", rng.normal(bias_level, 1.2, shape), "2026-07-15T22:00:00", 0.001)
    write_frame(PRO / f"dark-{index}.fits", rng.normal(bias_level + dark_rate * exposure, 1.4, shape), "2026-07-15T22:10:00")
    raw_flat = bias_level + dark_rate * exposure + 18000 * flat_response + rng.normal(0, 3, shape)
    write_frame(PRO / f"flat-{index}.fits", raw_flat, "2026-07-15T22:20:00")

def star_scene(target_flux: float):
    scene = np.full(shape, 200.0)
    for cx, cy, total_flux, sigma in [(48, 48, target_flux, 1.7), (25, 30, 7000, 1.8), (70, 27, 6500, 1.9), (68, 72, 6000, 1.7), (28, 70, 5500, 1.8)]:
        amplitude = total_flux / (2 * np.pi * sigma**2)
        scene += amplitude * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * sigma**2))
    return scene

for index, target_flux in enumerate([5000, 8200, 4700]):
    raw_science = bias_level + dark_rate * exposure + star_scene(target_flux) * flat_response + rng.normal(0, 2.2, shape)
    write_frame(PRO / f"science-night-{index + 1}.fits", raw_science, f"2026-07-{16 + index:02d}T03:00:00")

print("Generated CSV, JSON, basic FITS, and professional bias/dark/flat/science set")
