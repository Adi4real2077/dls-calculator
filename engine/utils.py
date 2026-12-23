"""
Utility functions for cricket overs.balls <-> total balls conversion
and basic input validation.
"""


def overs_to_balls(overs: float) -> int:
    """
    Convert cricket overs.balls notation to total integer balls.
    Example:
        overs_to_balls(15.4) -> 94
        overs_to_balls(20.0) -> 120
    """
    if overs < 0:
        raise ValueError(f"Overs cannot be negative: {overs}")

    # Convert to string carefully to avoid floating-point issues like 15.399999
    whole_overs = int(overs)
    balls_part = round((overs - whole_overs) * 10)

    if balls_part < 0 or balls_part > 5:
        raise ValueError(
            f"Invalid overs.balls notation: {overs}. "
            "The decimal part (balls) must be between 0 and 5."
        )

    return whole_overs * 6 + balls_part


def balls_to_overs(balls: int) -> float:
    """
    Convert total integer balls back to cricket overs.balls notation.
    Example:
        balls_to_overs(94) -> 15.4
        balls_to_overs(120) -> 20.0
    """
    if balls < 0:
        raise ValueError(f"Balls cannot be negative: {balls}")

    whole_overs = balls // 6
    remaining_balls = balls % 6
    return float(f"{whole_overs}.{remaining_balls}")


def balls_to_decimal_overs(balls: int) -> float:
    """
    Convert total integer balls to true decimal overs for linear interpolation.
    Example:
        balls_to_decimal_overs(93) -> 15.5
    """
    if balls < 0:
        raise ValueError(f"Balls cannot be negative: {balls}")

    return balls / 6.0


def validate_wickets(wickets: int) -> None:
    """Ensure wickets lost is between 0 and 9."""
    if not isinstance(wickets, int) or wickets < 0 or wickets > 9:
        raise ValueError(f"Wickets lost must be an integer between 0 and 9, got {wickets}")
