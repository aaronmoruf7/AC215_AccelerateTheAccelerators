# The application schema

**MS3 plan, step 2.** This is the contract. The API (step 10), the database, and the model all read
it. Agreeing it once is cheaper than reconciling three versions of it later.

Field names, types and option lists below are taken from the trained model's own columns
(`data/processed/train.parquet`, 185 columns) and from the **"Data Dictionary" sheet of the GALI
workbook — 606 rows, one per variable, with the original survey wording.** Nothing here is invented:
the model expects these exact names and values.

Which fields to ask for at all comes from the model's top-importance features
(`docs/evidence/metrics-form.json`, the shipped 25-feature model). Which to *exclude* is a
deliberate product decision, recorded below.

---

## Part 1 — the six free-text questions

Adapted from Y Combinator's application. YC's own form is behind a login, so the wording comes from
third-party reconstructions; the first three appeared identically in two independent sources.

1. **What is your company going to make?** Please describe your product and what it does or will do.
2. **Why did you pick this idea to work on?** Do you have domain expertise in this area? How do you
   know people need what you're making?
3. **How do or will you make money?** How much could you make?
4. **Who are your competitors?** What do you understand about your business that they don't?
5. **How far along are you?** Are people using your product?
6. **What convinced you to apply to this accelerator?**

### Why these exist at all

Two reasons, and the second is structural, not cosmetic.

**A form of only numbers does not read like an application.** Twenty-five dropdowns is a survey, not
something a founder feels they applied with.

**The interview needs claims to test.** Its job is to assess fit against the rubric, and it chooses
each question from what the application leaves unresolved. If the founder never writes a sentence,
there is nothing to probe. The worked example in `docs/user-flows.md` — a founder writes "we have
paying customers and strong retention", the interview asks for the retention number, the founder
answers "eleven of the fourteen renewed" — **requires question 5 to exist.**

### These six are also the rubric

The four venture criteria are still unwritten. Whatever these questions are *about* is what the
rubric has to grade. Writing one is most of writing the other.

**None of the six feeds the model.** The ranking model was trained on GALI's structured columns and
has never seen free text. These answers go to the interview service and to the reviewer's eyes.

---

## Part 2 — the structured fields

Twenty fields. These are the top-importance features, minus the five excluded in Part 3.

### Venture

| field | type | question | values |
|---|---|---|---|
| `info_legal_status` | string | Legal status of venture | For-profit company · Nonprofit · Other · Undecided |
| `info_venture_country_hq` | string | Headquarter country | full country name, e.g. `United States of America`, `Kenya`. **136 appear in training. Names, not ISO codes.** |
| `info_sector` | string | Primary sector | Agriculture · Education · Health · Financial services · Information and communication technologies · Energy · Environment · Artisanal · Tourism · Water · Supply chain services · Housing development · Infrastructure/facilities development · Culture · Technical assistance services · Other |
| `info_has_website` | int | Has website | `0` or `1` |

### Money

| field | type | question | values |
|---|---|---|---|
| `fins_revenues_m1` | float | Revenue in the prior year | numeric, USD |
| `fins_revenues_sincefound` | float | Revenue since founding | numeric, USD |
| `inv_outequity_sincefound` | float | Equity financing since founding | numeric, USD |
| `inv_ownmoney_sincefound` | float | Owners' investment since founding | numeric, USD |
| `inv_totaldebt_m1` | float | Debt borrowed in the prior year | numeric, USD |
| `info_financial_goals` | string | Financial goals | Cover costs and earn some profit · Cover costs |
| `info_target_margin` | string | Target profit margin range | 0% - 5% · 6% - 10% · 11% - 15% · 16% - 20% · More than 20% |

**Currency and timing matter.** GALI financials reflect the **prior calendar year**, converted to
USD at the application year's mid-year rate. Get this wrong and every number is quietly wrong.

`info_target_margin` is **blank for roughly a third of training rows**, so treat it as optional and
expect its importance to be fragile.

### Size

| field | type | question |
|---|---|---|
| `fins_ft_employees_m1` | int | Number of full-time employees in the prior year |
| `fins_pt_employees_m1` | float | Number of part-time employees |

### Team

| field | type | question | values |
|---|---|---|---|
| `found_additional_cnt` | int | Number of additional founders | numeric |
| `found_name2_education` | string | Founder 2 highest level of education | Less than 9th grade · Primary school · Middle school · High school · Technical/Vocational degree · Associate Degree · Bachelors degree · Bachelors degree / Honours degree · Honours Degree · Some graduate degree · Masters Degree · PhD |
| `found_name3_education` | string | Founder 3 highest level of education | as above |
| `found_name2_prior_np` | int | Number of nonprofits founder 2 previously founded | `0`, `1`, `2` |

**These four are provisionally in and should be revisited.** Education is a choice, unlike
birthplace, but it tracks privilege closely. Decide after the fairness pass.

### What they want from the accelerator

One question, seven items, **ranked 1 (most important) to 7 (least important)**:

> "The following are some of the potential benefits that are typically associated with
> entrepreneurial accelerators. Please rank these benefits in terms of how important they are to
> your venture's development and success (1 being the most important and 7 being the least
> important)"

1. Network development (potential partners and customers)
2. **Business skills development** → `accel_ben_rank_business_skills`
3. Mentorship from business experts
4. Access and connections to potential investors/funders
5. **Securing direct venture funding** (grants or investments) → `accel_ben_rank_direct_funding`
6. Access to a group of like-minded entrepreneurs
7. Awareness and credibility (recognised programme, press/media exposure)

**Ask for all seven**, even though only the two in bold are top-importance features — a ranking with
five items missing is not a ranking. Each is a float, 1 to 7.

Worth noting on its own: *what a founder says they want from an accelerator* carries signal about
whether they will succeed.

---

## Part 3 — deliberately excluded

Five top-importance features are **not on the form**. A founder cannot change any of them, and
ranking someone on them is not defensible out loud.

| field | what it is |
|---|---|
| `found_name1_born` | Founder 1 country of birth |
| `found_name1_resides` | Founder 1 country of current residence |
| `found_name1_job2_country` | Country of founder 1's second job |
| `found_name2_age` | Founder 2 age |
| `impact_demog_group` | Demographic group impacted |

Excluding them costs measured AUC. **Report that cost rather than hiding it** — and the measurement
is in: **0.003**, from 0.742 to 0.739 between the `baseline` and `fair` variants. On precision at
the top of the queue it costs nothing at all; `fair` has the highest lift of any variant, 1.95×.
"We gave up three thousandths of a point of AUC to stop ranking founders on where they were born" is
a far stronger answer than 0.742 with birthplace quietly in the mix.

---

## Part 4 — the one field still undecided

### `fins_profit_m1` — profit margin in the prior year

It carries roughly **7× the importance of the next feature** and is partly circular: being
profitable is part of what the survival label measures.

**What it actually is** — and this answers a question that has been open in our notes. It is **not** a
numeric profit figure. It is a nine-option pull-down of self-reported ROI bands:

| count (train) | value |
|---|---|
| 1,688 | Negative ROI (venture lost money in year prior) |
| 1,590 | 0% - 5% |
| 667 | Not applicable (we are a nonprofit) |
| 605 | Unsure |
| 566 | More than 20% |
| 439 | 6% - 10% |
| 352 | 16% - 20% |
| 301 | 11% - 15% |
| 202 | *(blank)* |

Two consequences:

**"Missing" is encoded, not blank.** `Unsure`, `Not applicable (we are a nonprofit)` and a true blank
are three different things, and the model can split on each. Part of that 7× may be the model
learning from *who declines to answer*, not from profitability.

**It is a self-report.** The founder picks a band. Nothing is verified — which is consistent with the
interview rubric's own rule that founder-reported observations are not independent verification.

**Decision rule.** Step 6 retrains without it.
- If AUC barely moves → it comes off the form.
- If AUC drops a lot → it stays, and we say plainly in the presentation that our most predictive
  question is also our most circular one.

Until step 6 reports, treat the field as **optional in the schema** so neither answer forces a
rewrite.

---

## Part 5 — the request model

Step 10 lifts this straight out. Field names must match the model's columns exactly.

```python
from typing import Literal, Optional
from pydantic import BaseModel, Field

class AcceleratorRanking(BaseModel):
    """Ranking benefits, 1 = most important, 7 = least. All seven are asked."""
    network: int = Field(ge=1, le=7)
    business_skills: int = Field(ge=1, le=7)
    mentorship: int = Field(ge=1, le=7)
    access_investors: int = Field(ge=1, le=7)
    direct_funding: int = Field(ge=1, le=7)
    access_entrepreneurs: int = Field(ge=1, le=7)
    awareness_credibility: int = Field(ge=1, le=7)


class ApplicationIn(BaseModel):
    # --- the six free-text answers. Not seen by the model.
    what_you_make: str
    why_this_idea: str
    how_you_make_money: str
    competitors: str
    how_far_along: str
    why_this_accelerator: str

    # --- venture
    info_legal_status: Literal[
        "For-profit company", "Nonprofit", "Other", "Undecided"
    ]
    info_venture_country_hq: str          # full country name, not an ISO code
    info_sector: str                      # one of the 16 sector values
    info_has_website: int = Field(ge=0, le=1)

    # --- money. Prior calendar year, USD at that year's mid-year rate.
    fins_revenues_m1: float = Field(ge=0)
    fins_revenues_sincefound: float = Field(ge=0)
    inv_outequity_sincefound: float = Field(ge=0)
    inv_ownmoney_sincefound: float = Field(ge=0)
    inv_totaldebt_m1: float = Field(ge=0)
    info_financial_goals: Literal[
        "Cover costs and earn some profit", "Cover costs"
    ]
    info_target_margin: Optional[str] = None   # blank for ~1/3 of training rows

    # --- size
    fins_ft_employees_m1: int = Field(ge=0)
    fins_pt_employees_m1: float = Field(ge=0)

    # --- team
    found_additional_cnt: int = Field(ge=0)
    found_name2_education: Optional[str] = None
    found_name3_education: Optional[str] = None
    found_name2_prior_np: Optional[int] = Field(default=None, ge=0)

    # --- accelerator benefits, all seven ranked
    accel_benefits: AcceleratorRanking

    # --- undecided until step 6 reports
    fins_profit_m1: Optional[str] = None


class ApplicationOut(BaseModel):
    id: str
    score: int = Field(ge=0, le=100)    # the probability, as a score out of 100
    model_version: str                  # which of the three runs produced this
    created_at: str
```

### Two things the response has to carry

**`score` out of 100**, because that is what `docs/user-flows.md` says the reviewer sees.

**`model_version`.** When a reviewer asks *"why did this venture rank 12th?"*, the answer starts with
which model answered. That is the whole reason step 3 adds experiment tracking, and it is cheap to
record here and expensive to add later.
