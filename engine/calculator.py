"""
Core DLS Standard Edition calculation engine.
Computes available resources (R1, R2), Par Score, Revised Target Score,
and over-by-over Par Score Tables.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Union

import pandas as pd

from engine.resource_table import ResourceTable
from engine.utils import balls_to_overs, overs_to_balls

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "data" / "config.json"


@dataclass
class Interruption:
    """Represents a single rain stoppage during an innings."""

    overs_rem_before: float
    overs_rem_after: float
    wickets_lost: int


@dataclass
class DLSResult:
    """Structured output of a DLS target calculation."""

    format_name: str
    team1_score: int
    g50: float
    r1: float
    r2: float
    r1_loss: float
    r2_loss: float
    par_raw: float
    par_score: int
    target_score: int
    formula_used: str


def load_config(config_path: Optional[Union[str, Path]] = None) -> Dict:
    path = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    if not path.exists():
        raise FileNotFoundError(f"Config JSON not found at: {path}")
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


class DLSCalculator:
    def __init__(
        self,
        resource_table: Optional[ResourceTable] = None,
        config_path: Optional[Union[str, Path]] = None,
    ) -> None:
        self.table = resource_table if resource_table is not None else ResourceTable()
        self.config = load_config(config_path)

    @staticmethod
    def _compute_par(
        team1_score: int, r1: float, r2: float, g50: float
    ) -> tuple[float, int, str]:
        """Apply the three DLS Standard Edition formulas and return (raw, floor, label)."""
        if abs(r2 - r1) < 1e-9:
            par_raw = float(team1_score)
            formula_used = "R2 == R1: Par = S1"
        elif r2 < r1:
            par_raw = team1_score * (r2 / r1)
            formula_used = "R2 < R1: Par = S1 * (R2 / R1)"
        else:
            par_raw = team1_score + g50 * ((r2 - r1) / 100.0)
            formula_used = "R2 > R1: Par = S1 + G50 * (R2 - R1) / 100"

        # round(..., 9) guards against floating-point artifacts like 212.99999999997
        par_score = math.floor(round(par_raw, 9))
        return par_raw, par_score, formula_used

    def calculate_innings_resources(
        self,
        scheduled_overs: float,
        interruptions: Optional[List[Interruption]] = None,
    ) -> Dict[str, float]:
        """
        Calculate starting resource, total resource lost, and final
        available resource percentage for an innings.
        """
        starting_resource = self.table.get_resource_from_overs(scheduled_overs, 0)
        total_loss = 0.0

        for stop in interruptions or []:
            if stop.overs_rem_after > stop.overs_rem_before:
                raise ValueError(
                    f"overs_rem_after ({stop.overs_rem_after}) cannot exceed "
                    f"overs_rem_before ({stop.overs_rem_before})."
                )
            res_before = self.table.get_resource_from_overs(
                stop.overs_rem_before, stop.wickets_lost
            )
            res_after = self.table.get_resource_from_overs(
                stop.overs_rem_after, stop.wickets_lost
            )
            total_loss += res_before - res_after

        available = max(starting_resource - total_loss, 0.0)
        return {
            "starting": round(starting_resource, 4),
            "loss": round(total_loss, 4),
            "available": round(available, 4),
        }

    def calculate_target(
        self,
        team1_score: int,
        format_name: str = "ODI",
        team1_scheduled_overs: Optional[float] = None,
        team2_scheduled_overs: Optional[float] = None,
        team1_interruptions: Optional[List[Interruption]] = None,
        team2_interruptions: Optional[List[Interruption]] = None,
        g50: Optional[float] = None,
    ) -> DLSResult:
        """Compute R1, R2, Par Score, and Target Score for Team 2."""
        fmt_key = format_name.upper()
        formats = self.config.get("formats", {})
        if fmt_key not in formats:
            raise ValueError(
                f"Unknown format '{format_name}'. Valid formats: {list(formats.keys())}"
            )

        fmt_cfg = formats[fmt_key]
        max_overs = float(fmt_cfg["max_overs"])
        g50_val = float(g50) if g50 is not None else float(fmt_cfg["default_g50"])

        t1_overs = float(team1_scheduled_overs) if team1_scheduled_overs is not None else max_overs
        t2_overs = float(team2_scheduled_overs) if team2_scheduled_overs is not None else max_overs

        t1_res = self.calculate_innings_resources(t1_overs, team1_interruptions)
        t2_res = self.calculate_innings_resources(t2_overs, team2_interruptions)

        r1 = t1_res["available"]
        r2 = t2_res["available"]

        if r1 <= 0:
            raise ValueError("Team 1 available resources (R1) must be greater than 0.")

        par_raw, par_score, formula_used = self._compute_par(team1_score, r1, r2, g50_val)
        target_score = par_score + 1

        return DLSResult(
            format_name=fmt_key,
            team1_score=team1_score,
            g50=g50_val,
            r1=r1,
            r2=r2,
            r1_loss=t1_res["loss"],
            r2_loss=t2_res["loss"],
            par_raw=round(par_raw, 4),
            par_score=par_score,
            target_score=target_score,
            formula_used=formula_used,
        )

    def generate_par_table(
        self,
        team1_score: int,
        format_name: str = "ODI",
        team1_scheduled_overs: Optional[float] = None,
        team2_scheduled_overs: Optional[float] = None,
        team1_interruptions: Optional[List[Interruption]] = None,
        team2_interruptions: Optional[List[Interruption]] = None,
        g50: Optional[float] = None,
        min_overs_for_result: Optional[float] = None,
    ) -> pd.DataFrame:
        """
        Generate a broadcast-style over-by-over Par Score Table for Team 2's chase.

        Rows represent completed overs (starting from min_overs_for_result up to
        Team 2's total available overs); columns represent wickets lost (0-9).

        Note: When Team 2 already has completed rain interruptions, the table
        projects forward using Team 2's revised available overs and current
        allocated resource (R2).
        """
        fmt_key = format_name.upper()
        formats = self.config.get("formats", {})
        if fmt_key not in formats:
            raise ValueError(
                f"Unknown format '{format_name}'. Valid formats: {list(formats.keys())}"
            )

        fmt_cfg = formats[fmt_key]
        max_overs = float(fmt_cfg["max_overs"])
        g50_val = float(g50) if g50 is not None else float(fmt_cfg["default_g50"])
        min_ov = (
            float(min_overs_for_result)
            if min_overs_for_result is not None
            else float(fmt_cfg["min_overs_for_result"])
        )

        t1_overs = float(team1_scheduled_overs) if team1_scheduled_overs is not None else max_overs
        t2_overs = float(team2_scheduled_overs) if team2_scheduled_overs is not None else max_overs

        t1_res = self.calculate_innings_resources(t1_overs, team1_interruptions)
        t2_res = self.calculate_innings_resources(t2_overs, team2_interruptions)

        r1 = t1_res["available"]
        r2_allocated = t2_res["available"]

        if r1 <= 0:
            raise ValueError("Team 1 available resources (R1) must be greater than 0.")

        t2_sched_balls = overs_to_balls(t2_overs)
        t2_lost_balls = sum(
            overs_to_balls(s.overs_rem_before) - overs_to_balls(s.overs_rem_after)
            for s in (team2_interruptions or [])
        )
        t2_avail_balls = max(t2_sched_balls - t2_lost_balls, 0)
        min_balls = overs_to_balls(min_ov)

        if t2_avail_balls < min_balls:
            return pd.DataFrame()

        # Build checkpoints: full overs from ceil(min_overs) to floor(t2_avail_overs),
        # plus exact endpoints if min_overs or t2_avail_overs has partial balls.
        checkpoints: List[int] = []
        if min_balls % 6 != 0:
            checkpoints.append(min_balls)

        start_full_over = math.ceil(min_balls / 6)
        end_full_over = t2_avail_balls // 6
        for ov in range(start_full_over, end_full_over + 1):
            checkpoints.append(ov * 6)

        if t2_avail_balls not in checkpoints:
            checkpoints.append(t2_avail_balls)

        rows: List[Dict[str, object]] = []
        for bowled_balls in checkpoints:
            rem_balls = t2_avail_balls - bowled_balls
            row: Dict[str, object] = {
                "Overs Bowled": f"{balls_to_overs(bowled_balls):.1f}",
                "Overs Left": f"{balls_to_overs(rem_balls):.1f}",
            }
            for wkt in range(10):
                rem_resource = self.table.get_resource(rem_balls, wkt)
                r2_at_point = max(r2_allocated - rem_resource, 0.0)
                _, par_score, _ = self._compute_par(team1_score, r1, r2_at_point, g50_val)
                row[f"{wkt} wkt"] = par_score
            rows.append(row)

        return pd.DataFrame(rows)
