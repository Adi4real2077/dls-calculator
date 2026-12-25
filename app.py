"""
Streamlit web interface for the DLS Standard Edition Calculator.
Run with: streamlit run app.py
"""

import pandas as pd
import streamlit as st

from engine.calculator import DLSCalculator, Interruption
from engine.validators import (
    DLSValidationError,
    evaluate_abandoned_chase,
    validate_match_inputs,
)

st.set_page_config(
    page_title="DLS Cricket Calculator",
    page_icon="🏏",
    layout="wide",
)


@st.cache_resource
def get_calculator() -> DLSCalculator:
    return DLSCalculator()


def init_state() -> None:
    defaults = {
        "t1_stops": [],
        "t2_stops": [],
        "next_stop_id": 1,
        "last_output": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def add_stop(state_key: str, default_before: float) -> None:
    row_id = st.session_state["next_stop_id"]
    st.session_state["next_stop_id"] += 1
    st.session_state[state_key].append(
        {
            "id": row_id,
            "before": default_before,
            "after": max(default_before - 5.0, 0.0),
            "wickets": 0,
        }
    )


def remove_stop(state_key: str, row_id: int) -> None:
    st.session_state[state_key] = [
        row for row in st.session_state[state_key] if row["id"] != row_id
    ]


def clear_all_stops() -> None:
    st.session_state["t1_stops"] = []
    st.session_state["t2_stops"] = []
    st.session_state["last_output"] = None


def render_interruptions(state_key: str, label: str, scheduled_overs: float) -> list[Interruption]:
    st.subheader(f"{label} Rain Interruptions")
    st.caption(
        "Enter **overs.balls** notation (`15.3` = 15 overs, 3 balls). "
        "Leave empty if the team was bowled out early without rain."
    )

    if st.button(f"+ Add {label} Interruption", key=f"add_{state_key}"):
        add_stop(state_key, min(scheduled_overs, 30.0))

    interruptions: list[Interruption] = []
    for idx, row in enumerate(st.session_state[state_key], start=1):
        rid = row["id"]
        c1, c2, c3, c4 = st.columns([2, 2, 2, 1])

        with c1:
            before = st.number_input(
                f"#{idx} Overs Left (Start)",
                min_value=0.0,
                max_value=50.0,
                value=float(row["before"]),
                step=0.1,
                format="%.1f",
                key=f"{state_key}_before_{rid}",
            )
        with c2:
            after = st.number_input(
                f"#{idx} Overs Left (Resume)",
                min_value=0.0,
                max_value=50.0,
                value=float(row["after"]),
                step=0.1,
                format="%.1f",
                key=f"{state_key}_after_{rid}",
                help="Enter 0.0 if rain ended the innings permanently at this stoppage.",
            )
        with c3:
            wickets = st.number_input(
                f"#{idx} Wickets Lost",
                min_value=0,
                max_value=9,
                value=int(row["wickets"]),
                step=1,
                key=f"{state_key}_wickets_{rid}",
            )
        with c4:
            st.markdown("<div style='padding-top: 28px;'></div>", unsafe_allow_html=True)
            if st.button("Remove", key=f"{state_key}_rm_{rid}"):
                remove_stop(state_key, rid)
                st.rerun()

        row["before"] = before
        row["after"] = after
        row["wickets"] = int(wickets)
        interruptions.append(
            Interruption(
                overs_rem_before=float(before),
                overs_rem_after=float(after),
                wickets_lost=int(wickets),
            )
        )

    if not interruptions:
        st.caption("No rain interruptions added.")

    return interruptions


def main() -> None:
    init_state()
    calc = get_calculator()
    formats = calc.config["formats"]

    st.title("🏏 DLS Method Calculator")
    st.caption(
        "Standard Edition calculator for revised targets, resource percentages, "
        "and live over-by-over Par Score Tables."
    )

    # Warning banner if the starter 8-row CSV is still in use
    if len(calc.table.df) < 51:
        st.warning(
            f"Loaded resource table has **{len(calc.table.df)} rows** instead of 51 (overs 50–0). "
            "Populate all 51 rows in `data/dls_resources.csv` for exact ball-by-ball accuracy."
        )

    # --- Sidebar: Match Settings ---
    with st.sidebar:
        st.header("Match Setup")
        format_options = list(formats.keys()) + ["CUSTOM"]
        selected_format = st.selectbox("Match Format", options=format_options, index=0)

        if selected_format == "CUSTOM":
            max_overs = float(
                st.number_input("Max Overs per Side", min_value=5.0, max_value=50.0, value=30.0, step=1.0)
            )
            min_overs = float(
                st.number_input(
                    "Min Overs for Result",
                    min_value=1.0,
                    max_value=max_overs,
                    value=min(10.0, max_overs),
                    step=1.0,
                )
            )
            default_g50 = 200.0
            calc_format_key = "ODI"
        else:
            fmt_cfg = formats[selected_format]
            max_overs = float(fmt_cfg["max_overs"])
            min_overs = float(fmt_cfg["min_overs_for_result"])
            default_g50 = float(fmt_cfg["default_g50"])
            calc_format_key = selected_format

        g50 = float(
            st.number_input(
                "G50 (Avg 50-over 1st-innings score)",
                min_value=50.0,
                max_value=500.0,
                value=default_g50,
                step=5.0,
                key=f"g50_{selected_format}",
                help="245 for Men's International/Pro, 200 for Women's/Associate/Club. Remains a 50-over value even in T20s.",
            )
        )

        st.divider()
        st.subheader("Scheduled Overs")
        t1_sched = float(
            st.number_input(
                "Team 1 Scheduled Overs",
                min_value=0.0,
                max_value=max_overs,
                value=max_overs,
                step=1.0,
                format="%.1f",
                key=f"t1_sched_{selected_format}",
            )
        )
        t2_sched = float(
            st.number_input(
                "Team 2 Scheduled Overs",
                min_value=0.0,
                max_value=max_overs,
                value=max_overs,
                step=1.0,
                format="%.1f",
                key=f"t2_sched_{selected_format}",
            )
        )

        st.divider()
        team1_score = int(
            st.number_input("Team 1 Final Score", min_value=0, max_value=1000, value=250, step=1)
        )

        abandoned_mode = st.checkbox("Match abandoned mid-chase?")
        team2_score = None
        if abandoned_mode:
            team2_score = int(
                st.number_input("Team 2 Score at Abandonment", min_value=0, max_value=1000, value=120, step=1)
            )
            st.caption("Set Team 2's final interruption **Overs Left (Resume)** to `0.0`.")

        st.divider()
        if st.button("Reset Interruptions", width="stretch"):
            clear_all_stops()
            st.rerun()

    # --- Main Area: Interruption Builders ---
    col_t1, col_t2 = st.columns(2)
    with col_t1:
        t1_interruptions = render_interruptions("t1_stops", "Team 1", t1_sched)
    with col_t2:
        t2_interruptions = render_interruptions("t2_stops", "Team 2", t2_sched)

    st.divider()

    if st.button("Calculate DLS Target", type="primary", width="stretch"):
        try:
            validation = validate_match_inputs(
                team1_score=team1_score,
                max_overs=max_overs,
                min_overs_for_result=min_overs,
                team1_scheduled_overs=t1_sched,
                team2_scheduled_overs=t2_sched,
                team1_interruptions=t1_interruptions,
                team2_interruptions=t2_interruptions,
                g50=g50,
                team2_score=team2_score,
            )

            if not validation.can_produce_result:
                st.session_state["last_output"] = {"status": "NO_RESULT", "message": validation.message}
            else:
                result = calc.calculate_target(
                    team1_score=team1_score,
                    format_name=calc_format_key,
                    team1_scheduled_overs=t1_sched,
                    team2_scheduled_overs=t2_sched,
                    team1_interruptions=t1_interruptions,
                    team2_interruptions=t2_interruptions,
                    g50=g50,
                )
                par_table = calc.generate_par_table(
                    team1_score=team1_score,
                    format_name=calc_format_key,
                    team1_scheduled_overs=t1_sched,
                    team2_scheduled_overs=t2_sched,
                    team1_interruptions=t1_interruptions,
                    team2_interruptions=t2_interruptions,
                    g50=g50,
                    min_overs_for_result=min_overs,
                )
                verdict = (
                    evaluate_abandoned_chase(team2_score, result.par_score)
                    if abandoned_mode and team2_score is not None
                    else None
                )
                st.session_state["last_output"] = {
                    "status": "OK",
                    "result": result,
                    "validation": validation,
                    "par_table": par_table,
                    "verdict": verdict,
                    "has_t2_stops": bool(t2_interruptions),
                    "format_label": selected_format,
                }
        except (DLSValidationError, ValueError) as exc:
            st.session_state["last_output"] = None
            st.error(f"**Input Error:** {exc}")
            st.info(
                "**Quick tip:** Check that overs decimals are between `.0` and `.5`, "
                "stoppages go in chronological order without overlapping, and wickets never decrease."
            )

    # --- Render Persisted Output ---
    output = st.session_state.get("last_output")
    if not output:
        return

    if output["status"] == "NO_RESULT":
        st.warning(output["message"])
        return

    result = output["result"]
    validation = output["validation"]
    par_table: pd.DataFrame = output["par_table"]
    verdict = output["verdict"]

    tab_summary, tab_par, tab_math = st.tabs(
        ["Summary & Resources", "Par Score Table", "Formula Breakdown"]
    )

    with tab_summary:
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Revised Target Score", result.target_score)
        m2.metric("Par Score (Tie)", result.par_score)
        m3.metric(
            "Team 1 Resource (R1)",
            f"{result.r1:.2f}%",
            delta=f"-{result.r1_loss:.2f}% lost" if result.r1_loss else None,
        )
        m4.metric(
            "Team 2 Resource (R2)",
            f"{result.r2:.2f}%",
            delta=f"-{result.r2_loss:.2f}% lost" if result.r2_loss else None,
        )

        if verdict is not None:
            if verdict["winner"] == "Tie":
                st.info(f"**Match Verdict:** {verdict['summary']}")
            else:
                st.success(f"**Match Verdict:** {verdict['summary']}")

        st.subheader("Resource Comparison (R1 vs R2)")
        chart_df = pd.DataFrame(
            {
                "Team": ["Team 1 (R1)", "Team 2 (R2)"],
                "Available (%)": [result.r1, result.r2],
                "Lost to Rain (%)": [result.r1_loss, result.r2_loss],
            }
        ).set_index("Team")
        st.bar_chart(
            chart_df,
            stack=True,
            color=["#1B5E20", "#B0BEC5"],
            y_label="Resource Percentage (%)",
            width="stretch",
        )

    with tab_par:
        st.subheader("Over-by-Over Par Score Table")
        if output["has_t2_stops"]:
            st.caption(
                "Team 2 has rain interruption(s) entered. Values project forward across Team 2's "
                "revised available overs using the current allocated resource (R2). "
                "Team 2 **wins** if strictly ahead of the cell value, **ties** if equal."
            )
        else:
            st.caption(
                "Shows the tie **Par Score** at the end of each over if rain permanently stops play. "
                "Team 2 **wins** if strictly above the cell value (**Par + 1**)."
            )

        if par_table.empty:
            st.warning("Not enough overs available to generate a Par Score Table.")
        else:
            # Quick lookup bar so users can inspect one specific over + wicket combination
            q1, q2, q3 = st.columns([2, 2, 3])
            with q1:
                chosen_over = st.selectbox(
                    "Highlight Overs Bowled",
                    options=list(par_table["Overs Bowled"]),
                    index=len(par_table) - 1,
                )
            with q2:
                chosen_wkt = st.selectbox(
                    "Wickets Lost",
                    options=[f"{w} wkt" for w in range(10)],
                    index=2,
                )
            with q3:
                cell_par = int(
                    par_table.loc[par_table["Overs Bowled"] == chosen_over, chosen_wkt].iloc[0]
                )
                st.metric(
                    f"Par at {chosen_over} ov ({chosen_wkt})",
                    cell_par,
                    delta=f"Need {cell_par + 1} to be ahead",
                )

            st.dataframe(par_table, width="stretch", hide_index=True)

            csv_bytes = par_table.to_csv(index=False).encode("utf-8")
            st.download_button(
                label="Download Par Table (CSV)",
                data=csv_bytes,
                file_name=f"dls_par_table_{output['format_label'].lower()}_{result.team1_score}.csv",
                mime="text/csv",
                width="stretch",
            )

    with tab_math:
        st.subheader("How This Result Was Calculated")
        st.info(
            f"**Formula applied:** `{result.formula_used}`  \n"
            f"**Team 1 Score (S1):** `{result.team1_score}` | **G50:** `{result.g50}`  \n"
            f"**R1 Available:** `{result.r1:.4f}%` (lost `{result.r1_loss:.4f}%`)  \n"
            f"**R2 Available:** `{result.r2:.4f}%` (lost `{result.r2_loss:.4f}%`)  \n"
            f"**Unrounded Par:** `{result.par_raw:.4f}` -> floored to **`{result.par_score}`** "
            f"(+1 for Target **`{result.target_score}`**)  \n"
            f"**Available Overs:** Team 1 = `{validation.team1_available_overs}`, "
            f"Team 2 = `{validation.team2_available_overs}` "
            f"(minimum required: `{validation.min_overs_required}`)"
        )
        st.caption(
            "Note: This app uses the publicly available **DLS Standard Edition** table. "
            "Official ICC international fixtures use the proprietary DLS 5.0 Professional Edition, "
            "so targets on recent international matches may differ by a few runs."
        )


if __name__ == "__main__":
    main()
