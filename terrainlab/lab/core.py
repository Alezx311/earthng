"""Shared pieces of the terrain lab: samples, filters, shading. numpy only."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'data' / 'terrainlab'
OUT = ROOT / 'out' / 'terrainlab'
# octave bands by wavelength (m): what a 1 m heightmap holds below a 30 m DEM, and a little over
WAVELENGTHS = (2, 4, 8, 16, 32, 64, 128, 256)


SOURCES = ('beamng', 'lidar', 'earthng')   # stock levels, real 1 m LiDAR, EarthNG's own ground


def source_of(level: str) -> str:
    for source in SOURCES:
        if (DATA / source / f'{level}.npz').exists():
            return source
    raise FileNotFoundError(f'no sample named {level} under {DATA}')


def load(level: str):
    """(heights float32 [n, n] m, layers u8 [n, n], meta) of a sample: an extracted stock level
    (tools/beamng_extractor.py), a LiDAR site (dataset_downloader.py) or EarthNG's own ground
    (earthng_ground.py)."""
    folder = DATA / source_of(level)
    data = np.load(folder / f'{level}.npz')
    meta = json.loads((folder / f'{level}.json').read_text(encoding='utf-8'))
    return data['heights'], data['layers'], meta


def levels(source: str = 'beamng') -> list[str]:
    return sorted(p.stem for p in (DATA / source).glob('*.npz'))


def _pad(h: np.ndarray, pad: int) -> np.ndarray:
    return np.pad(h, pad, mode='reflect') if pad else h


def spectrum(h: np.ndarray, square: float, pad: int = 0):
    """rfft2 of h (reflect-padded) and the radial frequency (cycles a metre) of every bin."""
    p = _pad(h.astype(np.float32), pad)
    f = np.fft.rfft2(p)
    fy = np.fft.fftfreq(p.shape[0], square)[:, None]
    fx = np.fft.rfftfreq(p.shape[1], square)[None, :]
    return f, np.sqrt(fx * fx + fy * fy).astype(np.float32), p.shape


def band_weight(freq: np.ndarray, wavelength: float) -> np.ndarray:
    """Raised cosine in log2(frequency), one octave either side of 1 / wavelength: the weights of
    neighbouring octaves sum to one."""
    with np.errstate(divide='ignore'):
        d = np.abs(np.log2(np.maximum(freq, 1e-12) * wavelength))
    return np.where(d < 1, np.cos(d * (np.pi / 2)) ** 2, 0).astype(np.float32)


def bands(h: np.ndarray, square: float, wavelengths=WAVELENGTHS, pad: int = 128) -> dict[float, np.ndarray]:
    """h split into octave bands: {wavelength m: float32 [n, n]}. Bands under two squares are skipped."""
    f, freq, shape = spectrum(h, square, pad)
    out = {}
    for w in wavelengths:
        if w < 2 * square:
            continue
        part = np.fft.irfft2(f * band_weight(freq, w), s=shape)
        out[w] = part[pad:shape[0] - pad, pad:shape[1] - pad].astype(np.float32) if pad else part.astype(np.float32)
    return out


def lowpass(h: np.ndarray, square: float, wavelength: float, pad: int = 128) -> np.ndarray:
    """h with everything shorter than `wavelength` removed (Gaussian, half power at the wavelength)."""
    f, freq, shape = spectrum(h, square, pad)
    sigma = wavelength * 0.1325   # exp(-2 pi^2 sigma^2 f^2) = 1/sqrt(2) at f = 1 / wavelength
    part = np.fft.irfft2(f * np.exp(-2 * (np.pi * sigma * freq) ** 2), s=shape)
    return (part[pad:shape[0] - pad, pad:shape[1] - pad] if pad else part).astype(np.float32)


def slope_deg(h: np.ndarray, square: float) -> np.ndarray:
    gy, gx = np.gradient(h.astype(np.float32), square)
    return np.degrees(np.arctan(np.hypot(gx, gy))).astype(np.float32)


def hillshade(h: np.ndarray, square: float, azimuth: float = 315, altitude: float = 35, z: float = 1) -> np.ndarray:
    """0..1 shade of a heightmap with row 0 south (the image comes out north up)."""
    gy, gx = np.gradient(h.astype(np.float32) * z, square)
    az, alt = np.radians(azimuth), np.radians(altitude)
    # light direction (east, north, up); the surface normal is (-gx, -gy, 1)
    lx, ly, lz = np.sin(az) * np.cos(alt), np.cos(az) * np.cos(alt), np.sin(alt)
    shade = (-gx * lx - gy * ly + lz) / np.sqrt(gx * gx + gy * gy + 1)
    return np.clip(shade, 0, 1)[::-1]


def downsample(h: np.ndarray, factor: int) -> np.ndarray:
    """Block means: what a DEM of `factor` squares a sample keeps."""
    n0, n1 = h.shape[0] // factor * factor, h.shape[1] // factor * factor
    return h[:n0, :n1].reshape(n0 // factor, factor, n1 // factor, factor).mean((1, 3)).astype(np.float32)


def upsample(low: np.ndarray, factor: int, shape) -> np.ndarray:
    """Bilinear back to `shape` (samples at block centres), as the generator's demAt reads a grid."""
    def axis(n, m):
        pos = (np.arange(n) + .5) / factor - .5
        i = np.clip(np.floor(pos).astype(int), 0, m - 2)
        return i, np.clip(pos - i, 0, 1).astype(np.float32)
    iy, ty = axis(shape[0], low.shape[0])
    ix, tx = axis(shape[1], low.shape[1])
    a = low[iy][:, ix] * (1 - tx) + low[iy][:, ix + 1] * tx
    b = low[iy + 1][:, ix] * (1 - tx) + low[iy + 1][:, ix + 1] * tx
    return (a * (1 - ty[:, None]) + b * ty[:, None]).astype(np.float32)


def save_gray(path: Path, image: np.ndarray) -> None:
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray((np.clip(image, 0, 1) * 255).astype(np.uint8)).save(path)
