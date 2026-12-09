"""Grid-based crowd density: people per m² averaged over a 3x3-cell window.

Simple and fast (numpy only). For calibration-grade numbers use Voronoi density (PedPy) later.
"""
import numpy as np


class DensityGrid:
    def __init__(self, bounds: tuple[float, float, float, float], cell: float = 1.0):
        self.x0, self.y0, x1, y1 = bounds
        self.cell = cell
        self.nx = int(np.ceil((x1 - self.x0) / cell))
        self.ny = int(np.ceil((y1 - self.y0) / cell))
        self.peak = np.zeros((self.ny, self.nx), dtype=np.float32)
        self.peak_t = np.zeros((self.ny, self.nx), dtype=np.float32)

    def density(self, xy: np.ndarray) -> np.ndarray:
        """Density field (p/m²) for an array of positions shape (n, 2)."""
        counts = np.zeros((self.ny, self.nx), dtype=np.float32)
        if len(xy):
            ix = ((xy[:, 0] - self.x0) / self.cell).astype(int)
            iy = ((xy[:, 1] - self.y0) / self.cell).astype(int)
            ok = (ix >= 0) & (ix < self.nx) & (iy >= 0) & (iy < self.ny)
            np.add.at(counts, (iy[ok], ix[ok]), 1)
        # 3x3 box sum via padding + shifted adds
        p = np.pad(counts, 1)
        box = sum(p[dy:dy + self.ny, dx:dx + self.nx] for dy in range(3) for dx in range(3))
        return box / (9 * self.cell * self.cell)

    def add_frame(self, xy: np.ndarray, t: float) -> float:
        """Update peak density map; return the max density in this frame."""
        return self.update_peak(self.density(xy), t)

    def update_peak(self, d: np.ndarray, t: float) -> float:
        """Fold an already computed density field into the peak map; return its max."""
        higher = d > self.peak
        self.peak[higher] = d[higher]
        self.peak_t[higher] = t
        return float(d.max()) if d.size else 0.0

    def hotspots(self, threshold: float, min_sep_m: float = 12, limit: int = 8) -> list[dict]:
        """Locations whose peak density reached the threshold, strongest first, spread apart."""
        iy, ix = np.where(self.peak >= threshold)
        order = np.argsort(-self.peak[iy, ix])
        found = []
        for k in order:
            x = self.x0 + (ix[k] + 0.5) * self.cell
            y = self.y0 + (iy[k] + 0.5) * self.cell
            if all((x - h["xy"][0]) ** 2 + (y - h["xy"][1]) ** 2 > min_sep_m ** 2 for h in found):
                found.append({"xy": [round(float(x), 1), round(float(y), 1)], "peak": round(float(self.peak[iy[k], ix[k]]), 2),
                              "t": round(float(self.peak_t[iy[k], ix[k]]), 1)})
                if len(found) == limit:
                    break
        return found

    def sparse_peak(self, min_val: float = 0.5) -> list:
        """[ix, iy, density*100] for cells above min_val (for the viewer's peak heatmap)."""
        iy, ix = np.where(self.peak >= min_val)
        return [[int(a), int(b), int(self.peak[b, a] * 100)] for a, b in zip(ix, iy)]

    def mask(self, poly) -> np.ndarray:
        """Boolean grid of cells whose centre lies inside a shapely polygon."""
        from shapely import contains_xy
        xs = self.x0 + (np.arange(self.nx) + 0.5) * self.cell
        ys = self.y0 + (np.arange(self.ny) + 0.5) * self.cell
        gx, gy = np.meshgrid(xs, ys)
        return contains_xy(poly, gx, gy)
