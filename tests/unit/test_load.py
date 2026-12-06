"""Unit tests for the load-model registry."""

import pytest

from engine import load
from engine.load import AthleteInput, LoadModel, LoadScore, RideInput

POWER_RIDE = RideInput(duration_seconds=3600, normalized_power=250, average_hr=150)
HR_RIDE = RideInput(duration_seconds=3600, average_hr=150)
ATHLETE = AthleteInput(ftp=250, max_hr=185, resting_hr=60)


class TestDefaultOrder:
    def test_power_wins_when_there_is_power(self):
        s = load.score(POWER_RIDE, ATHLETE)
        assert (s.model, s.version, s.load, s.intensity_factor) == ("power_np", 1, 100.0, 1.0)

    def test_falls_back_to_hr(self):
        s = load.score(HR_RIDE, ATHLETE)
        assert s.model == "hr_trimp"
        assert s.load > 0
        assert s.intensity_factor is None

    def test_no_ftp_falls_back_to_hr(self):
        assert load.score(POWER_RIDE, AthleteInput(max_hr=185)).model == "hr_trimp"

    def test_nothing_to_score(self):
        assert load.score(RideInput(duration_seconds=3600), ATHLETE) is None

    def test_average_watts_used_when_no_np(self):
        s = load.score(RideInput(duration_seconds=3600, average_watts=125), ATHLETE)
        assert s.load == 25.0


class TestNamedModel:
    def test_only_that_model_is_used(self):
        assert load.score(POWER_RIDE, ATHLETE, model="hr_trimp").model == "hr_trimp"

    def test_no_fallback(self):
        assert load.score(HR_RIDE, ATHLETE, model="power_np") is None

    def test_unknown_is_an_error(self):
        with pytest.raises(ValueError, match="Unknown load model"):
            load.score(POWER_RIDE, ATHLETE, model="nope")


class TestHrModel:
    def test_stream_preferred_over_average(self):
        uneven = [120] * 1800 + [180] * 1800
        from_stream = load.score(RideInput(3600, average_hr=150, heartrate=uneven), ATHLETE)
        from_avg = load.score(HR_RIDE, ATHLETE)
        assert from_stream.load > from_avg.load

    def test_needs_max_hr(self):
        assert load.score(HR_RIDE, AthleteInput(), model="hr_trimp") is None


class TestRegistry:
    def test_names_unique_and_scores_name_themselves(self):
        assert len(load.model_names()) == len(set(load.model_names()))
        for ride in (POWER_RIDE, HR_RIDE):
            for m in load.MODELS:
                s = m.score(ride, ATHLETE)
                if s is not None:
                    assert (s.model, s.version) == (m.name, m.version)

    def test_is_current(self):
        assert load.is_current("power_np", 1)
        assert not load.is_current("power_np", 0)
        assert not load.is_current("gone", 1)
        assert not load.is_current("", None)

    def test_added_model_is_selectable(self, monkeypatch):
        def flat(ride, athlete):
            return LoadScore(ride.duration_seconds / 60, "minutes", 3)

        model = LoadModel("minutes", 3, "One point per minute", "nothing", flat)
        monkeypatch.setattr(load, "MODELS", [*load.MODELS, model])
        assert load.score(HR_RIDE, ATHLETE, model="minutes").load == 60
        assert load.is_current("minutes", 3)
