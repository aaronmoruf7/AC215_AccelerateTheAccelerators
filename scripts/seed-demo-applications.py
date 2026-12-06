#!/usr/bin/env python3
"""Submit a spread of synthetic applications, so the reviewer queue shows a ranking.

    python scripts/seed-demo-applications.py                     # against the local stack
    python scripts/seed-demo-applications.py --api https://...   # against a deployed API
    python scripts/seed-demo-applications.py --dry-run           # print, submit nothing

Why this exists. `GET /applications` is the reviewer's queue -- the product's main
read, ranked by score. Until this script ran, the deployed database held seven rows
that were all the same venture, because every one of them was a smoke test from a
deploy or a debugging session. The endpoint was working and demonstrated nothing: a
queue of identical rows cannot show an ordering.

These eight are **synthetic**. No GALI respondent appears here, which matters because
the real data is licensed and describes identifiable ventures. They are written to
span the things the model actually keys on -- revenue, staff, prior margin, legal
status, country -- so the returned order is worth reading, including the two cases
the ranking gets visibly wrong.

Every value is a legal option from `src/api-service/schema.py`. Submitting twice adds
eight more rows: the API has no delete, by design for an append-only application log.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request

# Local by default. It used to be the deployed URL, which is now returning 500
# with billing off -- and defaulting to a public address meant a careless run
# wrote synthetic rows into the real queue.
DEFAULT_API = "http://localhost:9000"

# One shape for all eight, so a reader can diff them. Only the interesting fields
# vary; the accelerator-benefit ranking is held constant because it is one survey
# question and varying it would add noise rather than signal.
BENEFITS = {
    "network": 2, "business_skills": 4, "mentorship": 5, "access_investors": 3,
    "direct_funding": 1, "access_entrepreneurs": 7, "awareness_credibility": 6,
}


def app(
    name, country, sector, legal, revenue_m1, revenue_total, ft, pt,
    margin, profit, equity, ownmoney, debt, goals, website, founders, edu2,
    make, why, money, compet, far, accel,
):
    return {
        "venture_name": name,
        "answers": {
            "what_you_make": make,
            "why_this_idea": why,
            "how_you_make_money": money,
            "competitors": compet,
            "how_far_along": far,
            "why_this_accelerator": accel,
        },
        "info_legal_status": legal,
        "info_venture_country_hq": country,
        "info_sector": sector,
        "info_has_website": website,
        "fins_revenues_m1": revenue_m1,
        "fins_revenues_sincefound": revenue_total,
        "inv_outequity_sincefound": equity,
        "inv_ownmoney_sincefound": ownmoney,
        "inv_totaldebt_m1": debt,
        "info_financial_goals": goals,
        "info_target_margin": margin,
        "fins_ft_employees_m1": ft,
        "fins_pt_employees_m1": pt,
        "found_additional_cnt": founders,
        "found_name2_education": edu2,
        "found_name3_education": None,
        "found_name2_prior_np": 0,
        "accel_benefits": BENEFITS,
        "fins_profit_m1": profit,
    }


APPLICATIONS = [
    app("Clinic Records Co", "Nigeria", "Health", "For-profit company",
        320000.0, 760000.0, 19, 3.0, "More than 20%", "More than 20%",
        180000.0, 20000.0, 15000.0, "Cover costs and earn some profit", 1, 2,
        "Masters Degree",
        "Patient record software for private clinics that bills insurers in one pass.",
        "Two of us ran clinic operations and spent a third of every week on rejected claims.",
        "Per-clinic monthly licence, priced per practitioner seat.",
        "Paper files and one incumbent that charges in dollars and bills annually in advance.",
        "Forty-one clinics paying. Churn is two clinics in eighteen months.",
        "We want introductions to insurers, which is the bottleneck we cannot open ourselves."),

    app("Cold Chain Collective", "Kenya", "Supply chain services", "For-profit company",
        145000.0, 310000.0, 11, 8.0, "16% - 20%", "11% - 15%",
        90000.0, 12000.0, 30000.0, "Cover costs and earn some profit", 1, 1,
        "Bachelors degree",
        "Shared refrigerated transport for smallholder horticulture co-operatives.",
        "I managed a packhouse and watched a fifth of every harvest spoil between farm and market.",
        "Per-crate freight, with a lower rate for members who commit volume in advance.",
        "Open pickup trucks. We lose under 4% of a load against their 20%.",
        "Nine routes running weekly, serving about six hundred farmers.",
        "Route economics and fleet financing."),

    app("Solar Kiosk Collective", "Kenya", "Energy", "For-profit company",
        48000.0, 96000.0, 4, 6.0, "11% - 15%", "0% - 5%",
        25000.0, 8000.0, 0.0, "Cover costs and earn some profit", 1, 1,
        "Bachelors degree",
        "Solar charging kiosks for market traders.",
        "We ran three market stalls for six years and watched traders lose a day's income to a dead phone.",
        "Pay-per-charge, plus a monthly trader subscription.",
        "Diesel generator rental. We are cheaper after four months and we do not smell.",
        "Fourteen kiosks live. Eleven of the fourteen traders renewed.",
        "We need help with distribution, not with product."),

    app("Tabia Learning", "Uganda", "Education", "For-profit company",
        26000.0, 41000.0, 5, 11.0, "6% - 10%", "0% - 5%",
        15000.0, 6000.0, 2000.0, "Cover costs and earn some profit", 1, 2,
        "Bachelors degree",
        "After-school maths tutoring delivered in low-cost private schools.",
        "I taught in one of these schools for four years and the maths pass rate never moved.",
        "The school pays per pupil per term; parents pay nothing directly.",
        "Private tutors, who cost four times as much and do not report results.",
        "Twenty-two schools, about nineteen hundred pupils this term.",
        "We want to know whether to sell to schools or to districts."),

    app("Mazao Agritech", "Tanzania", "Agriculture", "For-profit company",
        9000.0, 14000.0, 3, 4.0, "6% - 10%", "Negative ROI (venture lost money in year prior)",
        5000.0, 9000.0, 1000.0, "Cover costs and earn some profit", 1, 1,
        "Technical/Vocational degree",
        "Soil testing as a service, with fertiliser recommendations by SMS.",
        "My family farms four acres and has bought the wrong fertiliser for twenty years.",
        "Per-test fee, and a margin on the fertiliser we then recommend.",
        "Government extension officers, who are free but visit twice a year.",
        "About four hundred tests done. The second season is where retention shows.",
        "Pricing. We do not know what a smallholder will pay for information."),

    app("Maji Works", "Rwanda", "Water", "For-profit company",
        3000.0, 3000.0, 2, 1.0, "0% - 5%", "Unsure",
        0.0, 4000.0, 0.0, "Cover costs", 1, 0,
        "Bachelors degree",
        "Borehole repair contracts for rural district water committees.",
        "I repaired boreholes for an NGO and saw the same pumps break for want of a service contract.",
        "An annual maintenance contract per borehole, paid by the district.",
        "Nobody. Repairs happen after failure, which is why they cost more.",
        "Two district pilots signed, eleven boreholes under contract.",
        "Help turning a pilot into a procurement framework."),

    app("Seed Share Trust", "Ghana", "Agriculture", "Nonprofit",
        0.0, 0.0, 1, 2.0, "0% - 5%", "Not applicable (we are a nonprofit)",
        0.0, 2000.0, 0.0, "Cover costs", 0, 0,
        "Masters Degree",
        "A seed library lending improved maize varieties to smallholders, repaid in kind at harvest.",
        "I ran a seed bank for a farmers' union and the repayment-in-kind model worked.",
        "Grant funded. Farmers repay in seed, not cash, which is the point.",
        "Commercial seed dealers, who sell for cash a smallholder does not have at planting.",
        "One district, about ninety farmers through two seasons.",
        "We need to know whether this can work without permanent grant funding."),

    app("Anwa Crafts", "Nigeria", "Artisanal", "For-profit company",
        1200.0, 1800.0, 1, 3.0, "0% - 5%", "Unsure",
        0.0, 1500.0, 0.0, "Cover costs", 0, 0,
        "High school",
        "Hand-woven textiles sold to boutiques in Lagos and Accra.",
        "My mother and I have woven for fifteen years and have never sold outside the market.",
        "Wholesale to boutiques, with a small direct-to-consumer line online.",
        "Imported printed fabric, which is cheaper and does not last.",
        "Three boutiques stocking us. Roughly forty pieces a month.",
        "We want to learn how to price and how to reach buyers abroad."),
]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default=DEFAULT_API, help="base URL of the API")
    ap.add_argument("--dry-run", action="store_true", help="print the payloads, submit nothing")
    args = ap.parse_args()

    if args.dry_run:
        for a in APPLICATIONS:
            print(json.dumps(a, indent=2))
        print(f"\n{len(APPLICATIONS)} applications, not submitted", file=sys.stderr)
        return 0

    print(f"submitting {len(APPLICATIONS)} applications to {args.api}")
    print("(the first may take ~20s: Cloud Run runs at min-instances=0, so it cold starts)\n")

    results, failed = [], 0
    for a in APPLICATIONS:
        body = json.dumps(a).encode()
        req = urllib.request.Request(
            f"{args.api}/applications", data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                out = json.loads(r.read())
            results.append((out["score"], out["venture_name"]))
            print(f"  {out['score']:>3}  {out['venture_name']}")
        except urllib.error.HTTPError as e:
            failed += 1
            print(f"  ---  {a['venture_name']}: HTTP {e.code} {e.read()[:300]!r}", file=sys.stderr)
        except OSError as e:
            failed += 1
            print(f"  ---  {a['venture_name']}: {e}", file=sys.stderr)

    print(f"\nsubmitted {len(results)}, failed {failed}")
    if results:
        print("\nby score, as the queue returns them:")
        for score, name in sorted(results, reverse=True):
            print(f"  {score:>3}  {name}")
    print(f"\nread the queue:  curl '{args.api}/applications?limit=20'")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
