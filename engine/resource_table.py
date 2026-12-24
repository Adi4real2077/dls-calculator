"""
Loads the DLS Standard Edition resource table and provides
ball-by-ball linear interpolation.
"""

from pathlib import Path
from typing import Optional, Union

import numpy as np
import pandas as pd

from engine.utils import balls_to_decimal_overs, overs_to_balls, validate_wickets

DEFAULT_CSV_PATH = Path(__file__).resolve().parent.parent / "data" / "dls_resources.csv"


class ResourceTable:
    def __init__(self, csv_path: Optional[Union[str, Path]] = None) -> None:
        path = Path(csv_path) if csv_path is not None else DEFAULT_CSV_PATH
        if not path.exists():
            raise FileNotFoundError(f"DLS resource CSV not found at: {path}")

        df = pd.read_csv(path)
        if "overs_remaining" not in df.columns:
            raise ValueError("CSV must contain an 'overs_remaining' column.")

        # np.interp requires x-values to be sorted ascending (0 -> 50)
        df = df.sort_values("overs_remaining", ascending=True).reset_index(drop=True)

        self.df: pd.DataFrame = df
        self.overs_axis: np.ndarray = df["overs_remaining"].to_numpy(dtype=float)
        self.max_overs: float = float(self.overs_axis[-1])
        self.max_balls: int = int(round(self.max_overs * 6))

    def get_resource(self, balls_remaining: int, wickets_lost: int) -> float:
        """
        Return the resource percentage (0.0 - 100.0) for exact balls remaining
        and wickets lost, linearly interpolating between table rows.
        """
        validate_wickets(wickets_lost)

        if balls_remaining < 0 or balls_remaining > self.max_balls:
            raise ValueError(
                f"balls_remaining must be between 0 and {self.max_balls}, got {balls_remaining}."
            )

        decimal_overs = balls_to_decimal_overs(balls_remaining)
        wicket_col = str(wickets_lost)

        if wicket_col not in self.df.columns:
            raise ValueError(f"Missing column '{wicket_col}' in resource CSV.")

        resource_axis = self.df[wicket_col].to_numpy(dtype=float)
        value = float(np.interp(decimal_overs, self.overs_axis, resource_axis))
        return round(value, 4)

    def get_resource_from_overs(self, overs_remaining: float, wickets_lost: int) -> float:
        """Convenience wrapper accepting cricket overs.balls notation (e.g., 15.3)."""
        balls = overs_to_balls(overs_remaining)
        return self.get_resource(balls, wickets_lost)
