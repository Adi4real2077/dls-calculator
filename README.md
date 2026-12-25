# DLS Method Calculator (Standard Edition)

Interactive Duckworth–Lewis–Stern (DLS) calculator built with Python and Streamlit.
Supports ODI, T20, Women's/Club List A, and custom limited-overs formats with multiple
rain interruptions, minimum-overs validation, mid-chase abandonment verdicts, and
exportable over-by-over Par Score Tables.

## Features
- Exact base-6 `overs.balls` conversion (e.g., `15.4` → `94` balls)
- Ball-by-ball linear interpolation over the DLS Standard Edition resource table
- Multiple chronological rain interruptions per innings
- Validation for impossible inputs and minimum-overs rules (20 ODI / 5 T20)
- Live Par Score Table with quick over/wicket lookup and CSV download
- Resource comparison chart (Available vs. Lost %) and formula breakdown

## Run Locally
```bash
git clone https://github.com/<your-username>/dls-calculator.git
cd dls-calculator
python -m venv venv
# Windows PowerShell: .\venv\Scripts\activate
# macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Run Tests
```bash
python -m pytest -v
```

## Disclaimer
Uses the publicly available **DLS Standard Edition** resource table (`data/dls_resources.csv`).
Official ICC international matches use the proprietary DLS 5.0 Professional Edition, so
targets on recent international fixtures may differ by a few runs.

**Live App:** [Try the DLS Calculator](https://dls-cricket-calculator.streamlit.app/)
