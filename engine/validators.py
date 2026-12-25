"""
Input validation and cricket match edge-case checks for the DLS calculator.
Handles invalid overs/wickets, overlapping stoppages, minimum-overs rules,
and mid-chase abandonment verdicts.
"""

from dataclasses import dataclass
from typing import Dict, List, Optional

from engine.calculator import Interruption
from engine.utils import balls_to_overs, overs_to_balls, validate_wickets


class DLSValidationError(ValueError):
    """Raised when match inputs violate cricket or DLS rules."""


@dataclass
class ValidationResult:
    """Summary returned after validating a match configuration."""

    can_produce_result: bool
    status: str  # "RESULT_POSSIBLE" or "NO_RESULT"
    team1_available_overs: float
    team2_available_overs: float
    min_overs_required: float
    message: str


def validate_score(score: int, label: str = "Team 1 score") -> None:
    if not isinstance(score, int) or isinstance(score, bool) or score < 0:
        raise DLSValidationError(f"{label} must be a non-negative integer, got {score}.")


def validate_g50(g50: float) -> None:
    if isinstance(g50, bool) or not isinstance(g50, (int, float)) or g50 <= 0:
        raise DLSValidationError(f"G50 must be a positive number, got {g50}.")


def validate_interruptions(
    scheduled_overs: float,
    interruptions: Optional[List[Interruption]],
    innings_label: str = "Innings",
) -> int:
    """
    Validate all rain interruptions in an innings and return total balls lost.
    Checks:
    - Valid base-6 overs.balls notation
    - Wickets lost between 0 and 9
    - Stoppages ordered chronologically without overlap
    - Wickets never decrease across later stoppages
    - No stoppage occurs after an innings was already abandoned (0.0 overs left)
    """
    try:
        scheduled_balls = overs_to_balls(scheduled_overs)
    except ValueError as exc:
        raise DLSValidationError(f"{innings_label} scheduled overs invalid: {exc}") from exc

    if scheduled_balls <= 0:
        raise DLSValidationError(f"{innings_label} scheduled overs must be greater than 0.")

    if not interruptions:
        return 0

    total_balls_lost = 0
    prev_after_balls = scheduled_balls
    prev_wickets = 0
    already_abandoned = False

    for idx, stop in enumerate(interruptions, start=1):
        prefix = f"{innings_label} interruption #{idx}"

        if already_abandoned:
            raise DLSValidationError(
                f"{prefix}: cannot add another stoppage after the innings was already "
                "abandoned (overs remaining reached 0.0)."
            )

        try:
            before_balls = overs_to_balls(stop.overs_rem_before)
            after_balls = overs_to_balls(stop.overs_rem_after)
        except ValueError as exc:
            raise DLSValidationError(f"{prefix}: {exc}") from exc

        try:
            validate_wickets(stop.wickets_lost)
        except ValueError as exc:
            raise DLSValidationError(f"{prefix}: {exc}") from exc

        if before_balls > scheduled_balls:
            raise DLSValidationError(
                f"{prefix}: overs remaining before stoppage ({stop.overs_rem_before}) "
                f"exceeds scheduled overs ({scheduled_overs})."
            )

        if after_balls > before_balls:
            raise DLSValidationError(
                f"{prefix}: overs remaining after stoppage ({stop.overs_rem_after}) "
                f"cannot exceed overs remaining before stoppage ({stop.overs_rem_before})."
            )

        if before_balls > prev_after_balls:
            raise DLSValidationError(
                f"{prefix}: stoppages must be ordered chronologically and cannot overlap. "
                f"Expected overs_rem_before <= {balls_to_overs(prev_after_balls)}, "
                f"got {stop.overs_rem_before}."
            )

        if stop.wickets_lost < prev_wickets:
            raise DLSValidationError(
                f"{prefix}: wickets lost cannot decrease during an innings "
                f"(previous: {prev_wickets}, got: {stop.wickets_lost})."
            )

        total_balls_lost += before_balls - after_balls
        prev_after_balls = after_balls
        prev_wickets = stop.wickets_lost

        if after_balls == 0:
            already_abandoned = True

    return total_balls_lost


def validate_match_inputs(
    team1_score: int,
    max_overs: float,
    min_overs_for_result: float,
    team1_scheduled_overs: float,
    team2_scheduled_overs: float,
    team1_interruptions: Optional[List[Interruption]] = None,
    team2_interruptions: Optional[List[Interruption]] = None,
    g50: Optional[float] = None,
    team2_score: Optional[int] = None,
) -> ValidationResult:
    """
    Validate all match parameters and check DLS minimum-overs rules.
    Raises DLSValidationError for impossible inputs; returns NO_RESULT status
    when valid inputs fall below the minimum overs needed for a valid match.
    """
    validate_score(team1_score, "Team 1 score")
    if team2_score is not None:
        validate_score(team2_score, "Team 2 score")
    if g50 is not None:
        validate_g50(g50)

    try:
        max_balls = overs_to_balls(max_overs)
        t1_sched_balls = overs_to_balls(team1_scheduled_overs)
        t2_sched_balls = overs_to_balls(team2_scheduled_overs)
        min_balls = overs_to_balls(min_overs_for_result)
    except ValueError as exc:
        raise DLSValidationError(f"Invalid format over configuration: {exc}") from exc

    if t1_sched_balls > max_balls or t2_sched_balls > max_balls:
        raise DLSValidationError(
            f"Scheduled overs cannot exceed format maximum ({max_overs} overs)."
        )

    t1_lost_balls = validate_interruptions(team1_scheduled_overs, team1_interruptions, "Team 1")
    t2_lost_balls = validate_interruptions(team2_scheduled_overs, team2_interruptions, "Team 2")

    t1_available_balls = t1_sched_balls - t1_lost_balls
    t2_available_balls = t2_sched_balls - t2_lost_balls

    if t1_available_balls <= 0:
        raise DLSValidationError(
            "Team 1 has 0 overs available after interruptions; a target cannot be computed."
        )

    t1_avail_overs = balls_to_overs(t1_available_balls)
    t2_avail_overs = balls_to_overs(t2_available_balls)

    if t2_available_balls < min_balls:
        return ValidationResult(
            can_produce_result=False,
            status="NO_RESULT",
            team1_available_overs=t1_avail_overs,
            team2_available_overs=t2_avail_overs,
            min_overs_required=min_overs_for_result,
            message=(
                f"No Result / Match Abandoned: Team 2 only has {t2_avail_overs} overs "
                f"available, below the {min_overs_for_result}-over minimum required for a result."
            ),
        )

    return ValidationResult(
        can_produce_result=True,
        status="RESULT_POSSIBLE",
        team1_available_overs=t1_avail_overs,
        team2_available_overs=t2_avail_overs,
        min_overs_required=min_overs_for_result,
        message="Valid match configuration. DLS target can be calculated.",
    )


def evaluate_abandoned_chase(team2_score: int, par_score: int) -> Dict[str, object]:
    """Compare Team 2's score against the Par Score when rain ends the chase."""
    validate_score(team2_score, "Team 2 score")
    diff = team2_score - par_score
    if diff > 0:
        return {
            "winner": "Team 2",
            "margin_runs": diff,
            "summary": f"Team 2 wins by {diff} run(s) (DLS method).",
        }
    if diff < 0:
        return {
            "winner": "Team 1",
            "margin_runs": abs(diff),
            "summary": f"Team 1 wins by {abs(diff)} run(s) (DLS method).",
        }
    return {
        "winner": "Tie",
        "margin_runs": 0,
        "summary": "Match Tied (DLS method): Team 2 finished level with the Par Score.",
    }
