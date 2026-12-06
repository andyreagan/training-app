"""
Unit tests for FTP estimation.

Pure math — no database, no Django ORM.
"""

import datetime

from engine import ftp
from engine.ftp import (
    FTPEstimate,
    FTPMethod,
    adjust_ftp_for_hr,
    estimate_ftp,
    estimate_ftp_from_best,
    estimate_ftp_from_curve,
)
from engine.power_curve import MergedCurvePoint, PowerCurvePoint


def _d(month, day):
    return datetime.date(2026, month, day)


def _make_curve(watts_by_duration: dict[int, float]) -> list[PowerCurvePoint]:
    return [
        PowerCurvePoint(duration_seconds=d, watts=w) for d, w in sorted(watts_by_duration.items())
    ]


# ── FTP estimation ────────────────────────────────────────────────────────────


class TestFTPEstimation:
    def test_too_short_returns_none(self):
        watts = [300] * (19 * 60)  # 19 min — too short
        assert estimate_ftp(watts) is None

    def test_exactly_20_min(self):
        watts = [300] * (20 * 60)
        est = estimate_ftp(watts)
        assert est is not None
        # 95% of 300 = 285
        assert est.ftp == 285
        assert est.method == "20min_95pct"
        assert est.raw_power == 300.0

    def test_with_variable_power(self):
        # 20 min at 280W, rest at 200W
        watts = [280] * (20 * 60) + [200] * (10 * 60)
        est = estimate_ftp(watts)
        assert est is not None
        # Best 20-min is 280, so FTP = 280 * 0.95 = 266
        assert est.ftp == 266
        assert est.method == "20min_95pct"

    def test_60min_ride_uses_more_conservative(self):
        # 20 min at 300W, 40 min at 250W
        watts = [300] * (20 * 60) + [250] * (40 * 60)
        est = estimate_ftp(watts)
        assert est is not None
        # 20-min method: 300 * 0.95 = 285
        # 60-min method: (20*300 + 40*250) / 60 = 267
        # Should pick the lower (more conservative) = 267
        assert est.ftp <= 285
        assert est.method == "60min_best"

    def test_60min_constant_power(self):
        watts = [275] * (60 * 60)
        est = estimate_ftp(watts)
        assert est is not None
        # Both methods give 275 (or 261 for 20-min * 0.95)
        # 60-min best = 275, 20-min * 0.95 = 261
        # More conservative = 261
        assert est.ftp == 261
        assert est.method == "20min_95pct"

    def test_negative_split_ride(self):
        # First half easy, second half hard
        watts = [200] * (30 * 60) + [300] * (30 * 60)
        est = estimate_ftp(watts)
        assert est is not None
        # Best 20-min is in the second half: 300
        # 20-min method: 300 * 0.95 = 285
        assert est.raw_power == 300.0 or est.method == "60min_best"


class TestEstimateFTPFromCurve:
    def test_from_single_activity_curve(self):
        curve = _make_curve({60: 350.0, 300: 300.0, 1200: 280.0})
        est = estimate_ftp_from_curve(curve)
        assert est is not None
        assert est.ftp == round(280.0 * 0.95)  # 266
        assert est.method == "20min_95pct"

    def test_with_60min(self):
        curve = _make_curve({1200: 280.0, 3600: 260.0})
        est = estimate_ftp_from_curve(curve)
        assert est is not None
        # 20min: 280 * 0.95 = 266,  60min: 260
        # More conservative = 260
        assert est.ftp == 260
        assert est.method == "60min_best"

    def test_no_20min_returns_none(self):
        curve = _make_curve({60: 400.0, 300: 350.0})
        est = estimate_ftp_from_curve(curve)
        assert est is None

    def test_from_merged_curve(self):
        merged = [
            MergedCurvePoint(60, 350.0, _d(3, 1), "A"),
            MergedCurvePoint(1200, 280.0, _d(3, 5), "B"),
        ]
        est = estimate_ftp_from_curve(merged)
        assert est is not None
        assert est.ftp == round(280.0 * 0.95)


# ── HR-adjusted FTP ──────────────────────────────────────────────────────────


class TestAdjustFTPForHR:
    def test_near_max_hr_small_adjustment(self):
        """At near-max HR (all-out), FTP shouldn't change much."""
        result = adjust_ftp_for_hr(ftp_raw=250, avg_hr=180, max_hr=185, resting_hr=60)
        assert result is not None
        # at 96% of reserve the adjustment is small (under 3%), not zero
        assert result.ftp_raw < result.ftp_adjusted <= round(result.ftp_raw * 1.03)
        assert result.confidence == "high"

    def test_submaximal_adjusts_up(self):
        """At moderate HR, FTP should be adjusted upward."""
        result = adjust_ftp_for_hr(ftp_raw=250, avg_hr=150, max_hr=185, resting_hr=60)
        assert result is not None
        assert result.ftp_adjusted > result.ftp_raw

    def test_adjustment_capped(self):
        """Adjustment should never exceed 1.15x."""
        result = adjust_ftp_for_hr(ftp_raw=250, avg_hr=100, max_hr=185, resting_hr=60)
        if result:
            assert result.ftp_adjusted <= round(250 * 1.15)

    def test_very_easy_returns_none(self):
        """Too-easy efforts (HR fraction < 0.50) can't meaningfully estimate FTP."""
        result = adjust_ftp_for_hr(ftp_raw=250, avg_hr=85, max_hr=185, resting_hr=60)
        assert result is None

    def test_confidence_levels(self):
        # High confidence: near max
        high = adjust_ftp_for_hr(ftp_raw=250, avg_hr=178, max_hr=185, resting_hr=60)
        assert high.confidence == "high"

        # Medium confidence: moderate
        med = adjust_ftp_for_hr(ftp_raw=250, avg_hr=155, max_hr=185, resting_hr=60)
        assert med.confidence == "medium"

        # Low confidence: submaximal
        low = adjust_ftp_for_hr(ftp_raw=250, avg_hr=125, max_hr=185, resting_hr=60)
        if low:
            assert low.confidence == "low"

    def test_invalid_inputs_return_none(self):
        assert adjust_ftp_for_hr(ftp_raw=0, avg_hr=145, max_hr=185) is None
        assert adjust_ftp_for_hr(ftp_raw=250, avg_hr=0, max_hr=185) is None
        assert adjust_ftp_for_hr(ftp_raw=250, avg_hr=145, max_hr=0) is None

    def test_monotonic_adjustment(self):
        """Lower HR fraction should give higher adjusted FTP."""
        results = []
        for hr in [130, 145, 160, 175]:
            result = adjust_ftp_for_hr(ftp_raw=250, avg_hr=hr, max_hr=185, resting_hr=60)
            if result:
                results.append(result.ftp_adjusted)
        # Higher HR = less adjustment needed, so adjusted FTP should decrease
        for i in range(len(results) - 1):
            assert results[i] >= results[i + 1]


# ── Method registry ───────────────────────────────────────────────────────────


class TestMethodRegistry:
    def test_builtin_method_names_are_unique(self):
        names = [m.name for m in ftp.METHODS]
        assert len(names) == len(set(names))

    def test_no_data_gives_none(self):
        assert estimate_ftp_from_best({}) is None

    def test_added_method_is_used_everywhere(self, monkeypatch):
        """A contributor's method only has to be appended to METHODS."""

        def eight_minute(best):
            watts = best.get(480)
            if not watts:
                return None
            return FTPEstimate(
                ftp=round(watts * 0.90), method="8min_90pct", duration_seconds=480, raw_power=watts
            )

        monkeypatch.setattr(
            ftp,
            "METHODS",
            [*ftp.METHODS, FTPMethod("8min_90pct", "90% of best 8 min", (480,), eight_minute)],
        )

        # A 10-minute ride is too short for the built-ins but not for this one.
        est = estimate_ftp([300] * 600)
        assert est is not None
        assert est.method == "8min_90pct"
        assert est.ftp == 270

        est = estimate_ftp_from_curve(_make_curve({480: 300.0}))
        assert est is not None
        assert est.ftp == 270


# ── Choosing a method ─────────────────────────────────────────────────────────


class TestChoosingAMethod:
    BEST = {1200: 300.0, 3600: 250.0}

    def test_default_is_lowest(self):
        assert estimate_ftp_from_best(self.BEST).method == "60min_best"

    def test_named_method_is_used_even_if_higher(self):
        est = estimate_ftp_from_best(self.BEST, method="20min_95pct")
        assert est.method == "20min_95pct"
        assert est.ftp == 285

    def test_named_method_without_data_gives_none(self):
        assert estimate_ftp_from_best({1200: 300.0}, method="60min_best") is None
        assert estimate_ftp([300] * 1500, method="60min_best") is None

    def test_unknown_method_is_an_error(self):
        import pytest

        with pytest.raises(ValueError, match="Unknown FTP method"):
            estimate_ftp_from_best(self.BEST, method="nope")


class TestHRAdjustmentIsSmooth:
    def test_no_adjustment_at_max(self):
        assert adjust_ftp_for_hr(250, 185, 185, 60).ftp_adjusted == 250

    def test_no_step_anywhere_and_never_decreasing_as_effort_drops(self):
        """Walking HR down 1 bpm at a time, the adjusted FTP never jumps."""
        previous = 1000
        for bpm in range(185, 122, -1):
            adjusted = adjust_ftp_for_hr(1000, bpm, 185, 60).ftp_adjusted
            assert 0 <= adjusted - previous <= 8, bpm
            previous = adjusted

    def test_cap_is_a_parameter(self):
        assert adjust_ftp_for_hr(1000, 130, 185, 60).ftp_adjusted == 1150
        assert adjust_ftp_for_hr(1000, 130, 185, 60, max_scale=1.05).ftp_adjusted == 1050
