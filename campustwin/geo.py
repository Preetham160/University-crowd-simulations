"""Local metric coordinate frame shared by SUMO, JuPedSim and the viewer.

x = metres east, y = metres north of the campus centre (from config).
An equirectangular projection is accurate to a few cm over a ~1 km campus,
so we avoid a heavy projection library.
"""
import math

EARTH_R = 6_371_008.8  # mean Earth radius, metres


class LocalFrame:
    def __init__(self, lat0: float, lon0: float):
        self.lat0, self.lon0 = lat0, lon0
        self.kx = math.radians(1) * EARTH_R * math.cos(math.radians(lat0))  # m per degree lon
        self.ky = math.radians(1) * EARTH_R                                 # m per degree lat

    def to_xy(self, lat: float, lon: float) -> tuple[float, float]:
        return ((lon - self.lon0) * self.kx, (lat - self.lat0) * self.ky)

    def to_latlon(self, x: float, y: float) -> tuple[float, float]:
        return (self.lat0 + y / self.ky, self.lon0 + x / self.kx)
