"""Deterministic hashing and value noise (no dependencies)."""
import math


def h(seed: int, x: int, y: int, salt: int = 0) -> float:
    v = (x * 374761393 + y * 668265263 + seed * 2246822519 + salt * 3266489917) & 0xFFFFFFFF
    v = ((v ^ (v >> 13)) * 1274126177) & 0xFFFFFFFF
    v ^= v >> 16
    return (v & 0xFFFFFF) / 0xFFFFFF


def _smooth(t):
    return t * t * (3 - 2 * t)


def _value(seed, x, y, salt):
    x0, y0 = math.floor(x), math.floor(y)
    fx, fy = _smooth(x - x0), _smooth(y - y0)
    a, b = h(seed, x0, y0, salt), h(seed, x0 + 1, y0, salt)
    c, d = h(seed, x0, y0 + 1, salt), h(seed, x0 + 1, y0 + 1, salt)
    top, bot = a + (b - a) * fx, c + (d - c) * fx
    return top + (bot - top) * fy


def fbm(seed, x, y, salt, scale, octaves=4):
    total, amp, freq, norm = 0.0, 1.0, 1.0 / scale, 0.0
    for i in range(octaves):
        total += _value(seed, x * freq, y * freq, salt + i * 101) * amp
        norm += amp
        amp *= 0.5
        freq *= 2
    return total / norm


def bearing(dx: int, dy: int) -> str:
    if dx == 0 and dy == 0:
        return "right here"
    ang = math.degrees(math.atan2(-dy, dx)) % 360
    names = ["east", "north-east", "north", "north-west", "west", "south-west", "south", "south-east"]
    return names[int((ang + 22.5) // 45) % 8]
