"""The ground's height under the square: Terrarium elevation tiles (Mapzen/AWS open data, z15,
about 3 m a pixel at Kyiv's latitude), cached on disk, smoothed a little, read bilinearly.

Heights are relative to the lowest point of the square, so the level starts at about z=0.
Without the tiles (no network), the ground is flat and the report says so.
"""
import io
import math
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

URL = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png'
Z = 15


def tile_xy(lat, lon, z=Z):
    n = 2 ** z
    x = (lon + 180) / 360 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return x, y


class Ground:
    def __init__(self, frame, half, cache, smooth=1.2):
        self.frame, self.half = frame, half
        s, w = frame.ll(-half - 50, -half - 50)
        n, e = frame.ll(half + 50, half + 50)
        x0, y0 = tile_xy(n, w)
        x1, y1 = tile_xy(s, e)
        tx0, ty0, tx1, ty1 = int(x0), int(y0), int(x1), int(y1)
        rows = []
        for ty in range(ty0, ty1 + 1):
            row = []
            for tx in range(tx0, tx1 + 1):
                row.append(self._tile(tx, ty, Path(cache)))
            rows.append(np.hstack(row))
        h = np.vstack(rows)
        h = blur(h.astype(np.float64), smooth).astype(np.float32)
        self.h, self.tx0, self.ty0 = h, tx0, ty0
        xs = np.linspace(-half, half, 101)
        grid = self.at(*np.meshgrid(xs, xs))
        self.base = float(grid.min())
        self.span = float(grid.max() - grid.min())

    @staticmethod
    def _tile(x, y, cache):
        path = cache / f'{Z}_{x}_{y}.png'
        if not path.exists():
            cache.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(URL.format(z=Z, x=x, y=y), headers={'User-Agent': 'earthng-static'})
            with urllib.request.urlopen(req, timeout=60) as r:
                path.write_bytes(r.read())
        a = np.asarray(Image.open(path).convert('RGB'), dtype=np.float64)
        return a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768

    def at(self, x, y):
        """Height (m above the square's lowest point, before that is known: absolute) at local x, y."""
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        lat = self.frame.lat + y / self.frame.ky
        lon = self.frame.lon + x / self.frame.kx
        n = 2 ** Z
        px = ((lon + 180) / 360 * n - self.tx0) * 256 - 0.5
        py = ((1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2 * n - self.ty0) * 256 - 0.5
        px = np.clip(px, 0, self.h.shape[1] - 1.001)
        py = np.clip(py, 0, self.h.shape[0] - 1.001)
        ix, iy = np.floor(px).astype(int), np.floor(py).astype(int)
        fx, fy = px - ix, py - iy
        h = self.h
        v = (h[iy, ix] * (1 - fx) * (1 - fy) + h[iy, ix + 1] * fx * (1 - fy) +
             h[iy + 1, ix] * (1 - fx) * fy + h[iy + 1, ix + 1] * fx * fy)
        return v - getattr(self, 'base', 0.0)


def blur(a, sigma):
    """A separable Gaussian blur in numpy (Pillow does not blur float images)."""
    r = max(1, int(sigma * 3))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    pad = np.pad(a, r, mode='edge')
    rows = sum(k[i] * pad[:, i:i + a.shape[1]] for i in range(2 * r + 1))
    return sum(k[i] * rows[i:i + a.shape[0], :] for i in range(2 * r + 1))


class Flat:
    base, span = 0.0, 0.0

    def at(self, x, y):
        return np.zeros_like(np.asarray(x, dtype=np.float64))
