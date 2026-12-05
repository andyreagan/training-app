"""Unit tests for engine.tss — pure Python, no database."""

import pytest

from engine.tss import compute_power_tss, normalized_power


class TestPowerTSS:
    def test_one_hour_at_ftp_is_100(self):
        result = compute_power_tss(250, 250, 3600)
        assert result.tss == 100.0
        assert result.intensity_factor == 1.0

    def test_scales_with_duration(self):
        assert compute_power_tss(250, 250, 1800).tss == 50.0

    def test_scales_with_intensity_squared(self):
        assert compute_power_tss(200, 250, 3600).tss == pytest.approx(64.0, abs=0.1)

    @pytest.mark.parametrize("np, ftp", [(None, 250), (200, None), (0, 250), (200, 0)])
    def test_missing_inputs(self, np, ftp):
        assert compute_power_tss(np, ftp, 3600) is None


class TestNormalizedPower:
    def test_steady_power_equals_average(self):
        assert normalized_power([200] * 600) == 200.0

    def test_variable_power_exceeds_average(self):
        watts = ([100] * 60 + [300] * 60) * 10
        assert normalized_power(watts) > sum(watts) / len(watts)

    def test_too_short(self):
        assert normalized_power([200] * 10) is None
