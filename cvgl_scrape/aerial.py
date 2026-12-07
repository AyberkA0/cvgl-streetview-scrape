"""Satellite patches centred on a position."""

import asyncio
import io
import math

from PIL import Image

from .net import fetch

TILE_URL = "https://mt1.google.com/vt/lyrs=s&x={}&y={}&z={}"
TILE = 256
EQUATOR = 2 * math.pi * 6378137
MAX_ZOOM = 20          # finest level with global satellite coverage


def pixel_position(lat, lon, zoom):
    """Web Mercator pixel coordinates of a point at the given zoom level."""
    scale = TILE * 2 ** zoom
    x = (lon + 180) / 360 * scale
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * scale
    return x, y


def ground_resolution(lat, zoom):
    """Metres per pixel at the given latitude and zoom level."""
    return EQUATOR * math.cos(math.radians(lat)) / (TILE * 2 ** zoom)


def zoom_for(lat, cover, size, max_zoom=MAX_ZOOM):
    """Lowest zoom level whose pixels are at least as fine as `cover` / `size` metres.

    The patch is then downsampled, never upsampled, unless even `max_zoom` is too coarse.
    """
    for zoom in range(max_zoom + 1):
        if ground_resolution(lat, zoom) <= cover / size:
            return zoom
    return max_zoom


async def fetch_window(session, x, y, extent, zoom):
    """The `extent` x `extent` pixel window of the zoom level centred on (x, y), and the
    offset of its exact edge inside the returned image."""
    left, top = math.floor(x - extent / 2), math.floor(y - extent / 2)
    right, bottom = math.ceil(x + extent / 2), math.ceil(y + extent / 2)
    coords = [(tx, ty)
              for tx in range(left // TILE, (right - 1) // TILE + 1)
              for ty in range(top // TILE, (bottom - 1) // TILE + 1)]
    bodies = await asyncio.gather(*(
        fetch(session, TILE_URL.format(tx, ty, zoom)) for tx, ty in coords
    ))
    window = Image.new("RGB", (right - left, bottom - top))
    for (tx, ty), body in zip(coords, bodies):
        window.paste(Image.open(io.BytesIO(body)), (tx * TILE - left, ty * TILE - top))
    return window, (x - extent / 2 - left, y - extent / 2 - top)


async def aerial_view(session, lat, lon, zoom, size, cover=None):
    """Downloads the north-up `size` x `size` patch centred on the position.

    Without `cover` the patch is `size` pixels of the given zoom level, so the ground it covers
    shrinks with cos(latitude). With `cover` (metres) it covers that much ground at every
    latitude: a window of the finest needed zoom level is resampled to `size` pixels.
    """
    if cover is None:
        x, y = pixel_position(lat, lon, zoom)
        window, _ = await fetch_window(session, round(x), round(y), size, zoom)
        return window
    zoom = zoom_for(lat, cover, size)
    extent = cover / ground_resolution(lat, zoom)
    window, (dx, dy) = await fetch_window(session, *pixel_position(lat, lon, zoom), extent, zoom)
    return window.resize((size, size), Image.LANCZOS, box=(dx, dy, dx + extent, dy + extent))
