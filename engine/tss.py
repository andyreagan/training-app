"""
Power-based Training Stress Score.

Pure Python — no Django imports.

    IF  = NP / FTP
    TSS = (seconds × NP × IF) / (FTP × 3600) × 100

One hour at exactly FTP is 100 TSS.

Reference
─────────
Coggan, A. & Allen, H.  Training and Racing with a Power Meter.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PowerTSS:
    intensity_factor: float  # NP / FTP, rounded to 3 dp
    tss: float  # rounded to 1 dp


def compute_power_tss(
    normalized_power: float | None,
    ftp: float | None,
    duration_seconds: float,
) -> PowerTSS | None:
    """
    TSS and IF for a ride, or None when power or FTP is missing.

    ``normalized_power`` may be average power when NP is unavailable; the
    result is then a slight underestimate for variable rides.
    """
    if not normalized_power or not ftp:
        return None
    if_val = round(normalized_power / ftp, 3)
    if not if_val:
        return None
    tss = round((duration_seconds * normalized_power * if_val) / (ftp * 3600) * 100, 1)
    return PowerTSS(intensity_factor=if_val, tss=tss)


def normalized_power(watts: list[int | float], window_seconds: int = 30) -> float | None:
    """
    Normalized Power from a 1 Hz power stream: the 4th root of the mean of
    the 30-second rolling average raised to the 4th power.

    Returns None for streams shorter than one window.
    """
    n = len(watts)
    if n < window_seconds:
        return None
    window_sum = float(sum(watts[:window_seconds]))
    total = (window_sum / window_seconds) ** 4
    for i in range(window_seconds, n):
        window_sum += watts[i] - watts[i - window_seconds]
        total += (window_sum / window_seconds) ** 4
    return round((total / (n - window_seconds + 1)) ** 0.25, 1)
