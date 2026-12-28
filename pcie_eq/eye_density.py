"""Count how often an eye diagram's traces pass each point."""

import numpy as np

__all__ = ["DENSITY_COLORS", "accumulate_eye_density", "density_levels"]

# One hue from dark to light. Zero is transparent, and the first step is already visible on black.
DENSITY_COLORS = ((20, 55, 130), (45, 135, 245), (240, 248, 255))
# Brightness follows the logarithm of the count, so that rare traces stay visible.
_LOG_RANGE = 20.0


def density_levels(density):
    """Map counts to 0..255. Any trace at all gives at least 1, the first visible color."""
    peak = density.max()
    if peak <= 0.0:
        return np.zeros(density.shape, dtype=np.uint8)
    level = np.log1p(_LOG_RANGE * density / peak) / np.log1p(_LOG_RANGE)
    return np.rint(np.where(density > 0.0, np.maximum(level * 255, 1.0), 0.0)).astype(np.uint8)


def accumulate_eye_density(wave, starts, length, y_limit, rows=200, columns_per_sample=4):
    """
    Return a (columns, rows) array covering length - 1 sample steps and -y_limit to y_limit.

    Samples are joined by straight lines. In every column, each trace adds a total of 1,
    shared equally by the rows that it crosses there. Steep edges are therefore fainter
    than flat levels, as on an oscilloscope. Values beyond y_limit count in the outer rows.
    """
    columns = (length - 1) * columns_per_sample
    starts = np.asarray(starts, dtype=int)
    if starts.size == 0:
        return np.zeros((columns, rows))

    traces = np.asarray(wave, dtype=float)[starts[:, None] + np.arange(length)]
    position = np.arange(columns + 1) / columns_per_sample
    left = np.minimum(position.astype(int), length - 2)
    fraction = position - left
    points = traces[:, left] * (1.0 - fraction) + traces[:, left + 1] * fraction
    row = np.clip(np.floor((points / y_limit + 1.0) / 2.0 * rows), 0, rows - 1).astype(int)

    low = np.minimum(row[:, :-1], row[:, 1:])
    high = np.maximum(row[:, :-1], row[:, 1:])
    share = (1.0 / (high - low + 1)).ravel()
    # Mark where each trace enters and leaves a column's rows. A running sum fills the rows between.
    offset = np.arange(columns) * (rows + 1)
    size = columns * (rows + 1)
    entered = np.bincount((low + offset).ravel(), weights=share, minlength=size)
    left_rows = np.bincount((high + 1 + offset).ravel(), weights=share, minlength=size)
    density = np.cumsum((entered - left_rows).reshape(columns, rows + 1), axis=1)[:, :rows]
    # The running sum leaves rounding errors where no trace passes.
    density[density < 1e-9] = 0.0
    return density
