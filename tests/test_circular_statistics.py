"""Unit tests for circular and vector-weighted directional statistics."""

import pytest

from gui_python.analysis.circular_statistics import (
    compute_circular_statistics,
    compute_vector_mean_wind,
)


def test_circular_mean_north_wrap_350_and_10():
    # Required verification case: 350° and 10° -> 0° (NOT arithmetic mean 180°!)
    res = compute_circular_statistics([350.0, 10.0])
    assert res.is_indeterminate is False
    assert res.mean_direction_deg == pytest.approx(0.0, abs=1e-6)
    assert res.resultant_length is not None and res.resultant_length > 0.98
    assert res.circular_std_deg is not None and res.circular_std_deg > 0.0


def test_circular_mean_opposing_0_and_180_indeterminate():
    # Required verification case: 0° and 180° -> indeterminate (R = 0)
    res = compute_circular_statistics([0.0, 180.0])
    assert res.is_indeterminate is True
    assert res.mean_direction_deg is None
    assert res.resultant_length == pytest.approx(0.0, abs=1e-9)


def test_circular_mean_empty_and_single():
    empty = compute_circular_statistics([])
    assert empty.n_samples == 0
    assert empty.is_indeterminate is True
    assert empty.mean_direction_deg is None

    single = compute_circular_statistics([270.0])
    assert single.n_samples == 1
    assert single.is_indeterminate is False
    assert single.mean_direction_deg == pytest.approx(270.0, abs=1e-6)
    assert single.resultant_length == pytest.approx(1.0, abs=1e-9)
    assert single.circular_std_deg == pytest.approx(0.0, abs=1e-9)


def test_vector_weighted_differs_from_unit_circular_mean():
    # Strong wind from 0° (10 m/s) vs weak wind from 180° (2 m/s):
    # Unit circular mean is indeterminate (R=0), while speed-weighted vector mean is 0° at 4 m/s!
    circ = compute_circular_statistics([0.0, 180.0])
    vec = compute_vector_mean_wind([10.0, 2.0], [0.0, 180.0])
    assert circ.is_indeterminate is True
    assert vec.is_indeterminate is False
    assert vec.vector_mean_direction_deg == pytest.approx(0.0, abs=1e-6)
    assert vec.vector_mean_speed_mps == pytest.approx(4.0, abs=1e-6)
