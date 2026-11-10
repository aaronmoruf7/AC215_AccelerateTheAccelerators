"""Score three contrasting applications against the served model.

Why this exists: the label used to waive the profitability test for any venture
answering "profit is not applicable to us", and the clearest evidence of the harm
was not an AUC number -- it was that a $0-revenue nonprofit with one member of
staff outranked a $320k venture with nineteen. That claim went into
docs/model-findings.md from a one-off container run that nobody could repeat, so
the moment the model changed the evidence went stale and silently wrong.

This makes the check reproducible. Run it after any change to the label, the
features or the variant being served:

    python scripts/score-examples.py

It loads the same bundle the API loads and calls the same Scorer, so it measures
the thing the reviewer would actually see.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src" / "api-service"))

import scoring  # noqa: E402

# The three ventures from docs/evidence/api-container-run.md. Only the fields the
# form collects are set; everything else reaches the model as missing, exactly as
# it would from a real submission.
EXAMPLES = [
    {
        "venture_name": "Seed Share Trust (nonprofit, $0 revenue, 1 staff)",
        "features": {
            "info_legal_status": "Nonprofit",
            "info_venture_country_hq": "Kenya",
            "info_sector": "Agriculture",
            "info_has_website": 1,
            "fins_revenues_m1": 0.0,
            "fins_revenues_sincefound": 0.0,
            "inv_outequity_sincefound": 0.0,
            "inv_ownmoney_sincefound": 2000.0,
            "inv_totaldebt_m1": 0.0,
            "info_financial_goals": "Cover costs with grants and donations",
            "info_target_margin": "Not applicable",
            "fins_ft_employees_m1": 1,
            "fins_pt_employees_m1": 0.0,
            "found_additional_cnt": 0,
            "fins_profit_m1": "Not applicable (we are a nonprofit)",
        },
    },
    {
        "venture_name": "Solar Kiosk Collective ($48k revenue, 4 FT + 6 PT)",
        "features": {
            "info_legal_status": "For-profit company",
            "info_venture_country_hq": "Kenya",
            "info_sector": "Energy",
            "info_has_website": 1,
            "fins_revenues_m1": 48000.0,
            "fins_revenues_sincefound": 96000.0,
            "inv_outequity_sincefound": 25000.0,
            "inv_ownmoney_sincefound": 8000.0,
            "inv_totaldebt_m1": 0.0,
            "info_financial_goals": "Cover costs and earn some profit",
            "info_target_margin": "11% - 15%",
            "fins_ft_employees_m1": 4,
            "fins_pt_employees_m1": 6.0,
            "found_additional_cnt": 1,
            "fins_profit_m1": "0% - 5%",
        },
    },
    {
        "venture_name": "Clinic Records Co ($320k revenue, 19 staff, >20% margin)",
        "features": {
            "info_legal_status": "For-profit company",
            "info_venture_country_hq": "Nigeria",
            "info_sector": "Health",
            "info_has_website": 1,
            "fins_revenues_m1": 320000.0,
            "fins_revenues_sincefound": 640000.0,
            "inv_outequity_sincefound": 150000.0,
            "inv_ownmoney_sincefound": 20000.0,
            "inv_totaldebt_m1": 0.0,
            "info_financial_goals": "Grow as large as possible",
            "info_target_margin": "More than 20%",
            "fins_ft_employees_m1": 19,
            "fins_pt_employees_m1": 0.0,
            "found_additional_cnt": 2,
            "fins_profit_m1": "More than 20%",
        },
    },
]


def main() -> int:
    model_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "models"
    scorer = scoring.Scorer.load(model_dir / scoring.MODEL_VARIANT / "model.joblib")
    print(f"variant {scorer.variant}   {len(scorer.feature_order)} features\n")

    scored = sorted(
        ((e["venture_name"], scorer.score(e["features"])) for e in EXAMPLES),
        key=lambda pair: -pair[1],
    )
    for rank, (name, score) in enumerate(scored, start=1):
        print(f"  {rank}. {score:3}   {name}")

    # The thing we actually want to know, stated rather than left to the reader.
    nonprofit = next(s for n, s in scored if n.startswith("Seed Share"))
    biggest = next(s for n, s in scored if n.startswith("Clinic Records"))
    print()
    if nonprofit > biggest:
        print(f"INVERTED: the $0-revenue nonprofit ({nonprofit}) still outranks "
              f"the $320k venture ({biggest}).")
    else:
        print(f"OK: the $320k venture ({biggest}) outranks the $0-revenue "
              f"nonprofit ({nonprofit}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
