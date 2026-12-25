"""
Unit tests for utilities, resource lookup, DLS formulas, and edge-case validators.
All exact numeric assertions use table anchor overs (50, 40, 30, 20, 10, 5, 1, 0)
so every test passes on both the 8-row starter CSV and the full 51-row table.
"""

import pytest

from engine.calculator import DLSCalculator, Interruption
from engine.resource_table import ResourceTable
from engine.utils import (
    balls_to_decimal_overs,
    balls_to_overs,
    overs_to_balls,
    validate_wickets,
)
from engine.validators import (
    DLSValidationError,
    evaluate_abandoned_chase,
    validate_match_inputs,
)


@pytest.fixture
def calc() -> DLSCalculator:
    return DLSCalculator()


@pytest.fixture
def table() -> ResourceTable:
    return ResourceTable()


# --- Day 2: Cricket math utilities ---

def test_overs_to_balls_valid():
    assert overs_to_balls(0.0) == 0
    assert overs_to_balls(15.4) == 94
    assert overs_to_balls(20.0) == 120
    assert overs_to_balls(49.5) == 299


@pytest.mark.parametrize("bad_overs", [-1.0, 15.6, 15.7, 2.9])
def test_overs_to_balls_invalid(bad_overs):
    with pytest.raises(ValueError):
        overs_to_balls(bad_overs)


def test_balls_conversions():
    assert balls_to_overs(94) == 15.4
    assert balls_to_overs(120) == 20.0
    assert balls_to_decimal_overs(93) == pytest.approx(15.5)


def test_validate_wickets_bounds():
    validate_wickets(0)
    validate_wickets(9)
    for bad in (-1, 10):
        with pytest.raises(ValueError):
            validate_wickets(bad)


# --- Day 3: Resource table & interpolation ---

def test_resource_table_anchors(table):
    assert table.get_resource_from_overs(50.0, 0) == 100.0
    assert table.get_resource_from_overs(20.0, 0) == 56.6
    assert table.get_resource_from_overs(20.0, 2) == 52.4
    assert table.get_resource_from_overs(0.0, 9) == 0.0


def test_resource_interpolation_is_monotonic(table):
    low = table.get_resource_from_overs(5.0, 0)
    mid = table.get_resource_from_overs(7.3, 0)
    high = table.get_resource_from_overs(10.0, 0)
    assert low < mid < high


# --- Day 4: Core DLS formulas ---

def test_uninterrupted_odi(calc):
    res = calc.calculate_target(275, "ODI")
    assert res.r1 == 100.0
    assert res.r2 == 100.0
    assert res.par_score == 275
    assert res.target_score == 276


def test_team2_shortened_r2_less_than_r1(calc):
    # Team 1 scores 250 (R1=100.0). Team 2 loses 30.0 -> 20.0 with 2 wkts down (loss=14.9, R2=85.1)
    res = calc.calculate_target(
        250,
        "ODI",
        team2_interruptions=[Interruption(30.0, 20.0, 2)],
    )
    assert res.r1 == pytest.approx(100.0)
    assert res.r2 == pytest.approx(85.1)
    assert res.par_raw == pytest.approx(212.75)
    assert res.par_score == 212
    assert res.target_score == 213


def test_team1_shortened_r2_greater_than_r1(calc):
    # Team 1 scores 220, loses 30.0 -> 20.0 with 3 wkts down (loss=12.5, R1=87.5). R2=100.0
    res = calc.calculate_target(
        220,
        "ODI",
        team1_interruptions=[Interruption(30.0, 20.0, 3)],
    )
    assert res.r1 == pytest.approx(87.5)
    assert res.r2 == pytest.approx(100.0)
    assert res.par_raw == pytest.approx(250.625)
    assert res.par_score == 250
    assert res.target_score == 251


def test_team1_bowled_out_early_no_adjustment(calc):
    # Team 1 all out in 35 overs without rain -> R1 remains 100.0 (no interruption added)
    res = calc.calculate_target(180, "ODI")
    assert res.r1 == 100.0
    assert res.target_score == 181


def test_multiple_interruptions_same_innings(calc):
    # Team 2 loses 40->30 at 1 wkt (84.2 - 71.8 = 12.4) and 20->10 at 4 wkts (44.6 - 28.3 = 16.3)
    # Total loss = 28.7, R2 = 71.3
    res = calc.calculate_target(
        300,
        "ODI",
        team2_interruptions=[
            Interruption(40.0, 30.0, 1),
            Interruption(20.0, 10.0, 4),
        ],
    )
    assert res.r2_loss == pytest.approx(28.7)
    assert res.r2 == pytest.approx(71.3)
    assert res.par_raw == pytest.approx(213.9)
    assert res.par_score == 213
    assert res.target_score == 214


def test_t20_interrupted_chase(calc):
    # T20 starts at 56.6. Team 2 loses 10->5 at 2 wkts (30.8 - 16.8 = 14.0), R2 = 42.6
    res = calc.calculate_target(
        180,
        "T20",
        team2_interruptions=[Interruption(10.0, 5.0, 2)],
    )
    assert res.r1 == pytest.approx(56.6)
    assert res.r2 == pytest.approx(42.6)
    assert res.par_raw == pytest.approx(180 * (42.6 / 56.6), abs=0.01)
    assert res.par_score == 135
    assert res.target_score == 136


def test_custom_g50_women_or_club(calc):
    # Team 1 loses 30->20 at 3 wkts (R1=87.5), G50=200 => Par = 200 + 200*(12.5/100) = 225.0 exact
    res = calc.calculate_target(
        200,
        "LIST_A_WOMEN_OR_CLUB",
        team1_interruptions=[Interruption(30.0, 20.0, 3)],
    )
    assert res.g50 == 200.0
    assert res.par_raw == pytest.approx(225.0)
    assert res.par_score == 225
    assert res.target_score == 226


def test_abandoned_mid_chase_verdicts(calc):
    # Team 2 chased 250 in ODI, stopped at 20.0 left with 2 wkts down and abandoned (after=0.0)
    # R2 = 100.0 - 52.4 = 47.6 => Par raw = 119.0 => Par = 119
    res = calc.calculate_target(
        250,
        "ODI",
        team2_interruptions=[Interruption(20.0, 0.0, 2)],
    )
    assert res.par_score == 119
    assert evaluate_abandoned_chase(125, res.par_score)["winner"] == "Team 2"
    assert evaluate_abandoned_chase(125, res.par_score)["margin_runs"] == 6
    assert evaluate_abandoned_chase(119, res.par_score)["winner"] == "Tie"
    assert evaluate_abandoned_chase(110, res.par_score)["winner"] == "Team 1"
    assert evaluate_abandoned_chase(110, res.par_score)["margin_runs"] == 9


# --- Day 5: Validators & edge cases ---

def test_minimum_overs_no_result_odi():
    # Scheduled 50, abandoned at 40 left -> only 10 overs played (< 20 minimum)
    status = validate_match_inputs(
        team1_score=250,
        max_overs=50.0,
        min_overs_for_result=20.0,
        team1_scheduled_overs=50.0,
        team2_scheduled_overs=50.0,
        team2_interruptions=[Interruption(40.0, 0.0, 1)],
    )
    assert status.can_produce_result is False
    assert status.status == "NO_RESULT"
    assert status.team2_available_overs == 10.0


def test_minimum_overs_exact_boundary_odi():
    # Scheduled 50, abandoned at 30 left -> exactly 20 overs played (>= 20 minimum)
    status = validate_match_inputs(
        team1_score=250,
        max_overs=50.0,
        min_overs_for_result=20.0,
        team1_scheduled_overs=50.0,
        team2_scheduled_overs=50.0,
        team2_interruptions=[Interruption(30.0, 0.0, 2)],
    )
    assert status.can_produce_result is True
    assert status.status == "RESULT_POSSIBLE"


def test_minimum_overs_t20_boundary():
    no_res = validate_match_inputs(160, 20.0, 5.0, 20.0, 4.0)
    ok_res = validate_match_inputs(160, 20.0, 5.0, 20.0, 5.0)
    assert no_res.status == "NO_RESULT"
    assert ok_res.status == "RESULT_POSSIBLE"


def test_invalid_overlapping_stoppages_raise():
    with pytest.raises(DLSValidationError):
        validate_match_inputs(
            240, 50.0, 20.0, 50.0, 50.0,
            team2_interruptions=[
                Interruption(40.0, 30.0, 1),
                Interruption(35.0, 25.0, 2),  # overlaps!
            ],
        )


def test_decreasing_wickets_raise():
    with pytest.raises(DLSValidationError):
        validate_match_inputs(
            240, 50.0, 20.0, 50.0, 50.0,
            team2_interruptions=[
                Interruption(40.0, 30.0, 3),
                Interruption(20.0, 10.0, 2),  # wickets went down!
            ],
        )


def test_stoppage_after_abandonment_raises():
    with pytest.raises(DLSValidationError):
        validate_match_inputs(
            240, 50.0, 20.0, 50.0, 50.0,
            team2_interruptions=[
                Interruption(20.0, 0.0, 3),
                Interruption(0.0, 0.0, 3),
            ],
        )


def test_invalid_overs_and_scores_raise():
    with pytest.raises(DLSValidationError):
        validate_match_inputs(-5, 50.0, 20.0, 50.0, 50.0)
    with pytest.raises(DLSValidationError):
        validate_match_inputs(200, 50.0, 20.0, 50.0, 50.0, g50=0)
    with pytest.raises(DLSValidationError):
        validate_match_inputs(
            200, 50.0, 20.0, 50.0, 50.0,
            team1_interruptions=[Interruption(25.7, 20.0, 1)],
        )
def test_par_table_final_row_matches_target(calc):
    res = calc.calculate_target(250, "ODI")
    df = calc.generate_par_table(250, "ODI")
    assert df.iloc[-1]["Overs Bowled"] == "50.0"
    assert df.iloc[-1]["Overs Left"] == "0.0"
    for w in range(10):
        assert df.iloc[-1][f"{w} wkt"] == res.par_score


def test_par_table_anchor_value_and_monotonicity(calc):
    df = calc.generate_par_table(250, "ODI")
    row_30 = df[df["Overs Bowled"] == "30.0"].iloc[0]
    assert row_30["2 wkt"] == 119  # R2 = 100 - 52.4 = 47.6 -> floor(250 * 0.476) = 119

    # Non-decreasing across wickets (fixed over) and across overs (fixed wicket)
    for _, row in df.iterrows():
        vals = [row[f"{w} wkt"] for w in range(10)]
        assert vals == sorted(vals)
    for w in range(10):
        col_vals = list(df[f"{w} wkt"])
        assert col_vals == sorted(col_vals)


def test_par_table_t20_and_interrupted_chase(calc):
    df_t20 = calc.generate_par_table(180, "T20")
    assert len(df_t20) == 16  # overs 5.0 through 20.0 inclusive
    assert df_t20.iloc[-1]["0 wkt"] == 180

    res_int = calc.calculate_target(
        250, "ODI", team2_interruptions=[Interruption(30.0, 20.0, 2)]
    )
    df_int = calc.generate_par_table(
        250, "ODI", team2_interruptions=[Interruption(30.0, 20.0, 2)]
    )
    assert df_int.iloc[-1]["Overs Bowled"] == "40.0"
    assert df_int.iloc[-1]["0 wkt"] == res_int.par_score == 212


def test_par_table_below_min_overs_empty(calc):
    assert calc.generate_par_table(180, "T20", team2_scheduled_overs=4.0).empty