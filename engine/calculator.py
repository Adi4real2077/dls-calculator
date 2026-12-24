"""
Core DLS Standard Edition calculation engine.
Computes available resources (R1, R2), Par Score, and Revised Target Score.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Union

from engine.resource_table import ResourceTable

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

        if abs(r2 - r1) < 1e-9:
            par_raw = float(team1_score)
            formula_used = "R2 == R1: Par = S1"
        elif r2 < r1:
            par_raw = team1_score * (r2 / r1)
            formula_used = "R2 < R1: Par = S1 * (R2 / R1)"
        else:
            par_raw = team1_score + g50_val * ((r2 - r1) / 100.0)
            formula_used = "R2 > R1: Par = S1 + G50 * (R2 - R1) / 100"

        # round(..., 9) guards against floating-point artifacts like 212.99999999997
        par_score = math.floor(round(par_raw, 9))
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
