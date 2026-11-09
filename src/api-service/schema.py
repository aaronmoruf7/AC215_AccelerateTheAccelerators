"""What an application is.

The contract lives in `docs/application-schema.md`; this is that document in
executable form. Field names match the model's training columns exactly, because
`scoring.py` builds the row it scores by name.

Two groups of fields, and the split is the point:

  free text    six questions, adapted from Y Combinator's application. The model
               never sees these. They exist so the interview has claims to test
               and so the form reads like an application rather than a survey.

  structured   the fields the ranking model was trained on. Nothing a founder
               cannot change is asked for -- see docs/application-schema.md part 3
               for the 19 protected characteristics that are deliberately absent.
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field

LEGAL_STATUS = Literal["For-profit company", "Nonprofit", "Other", "Undecided"]

FINANCIAL_GOALS = Literal["Cover costs and earn some profit", "Cover costs"]

MARGIN_BANDS = Literal["0% - 5%", "6% - 10%", "11% - 15%", "16% - 20%", "More than 20%"]

# Nine options, not a number. Three of them are ways of declining to answer, and
# the model can split on each -- see docs/application-schema.md part 4.
PROFIT_BANDS = Literal[
    "Negative ROI (venture lost money in year prior)",
    "0% - 5%", "6% - 10%", "11% - 15%", "16% - 20%", "More than 20%",
    "Not applicable (we are a nonprofit)",
    "Unsure",
]

SECTORS = Literal[
    "Agriculture", "Education", "Health", "Financial services",
    "Information and communication technologies", "Energy", "Environment",
    "Artisanal", "Tourism", "Water", "Supply chain services",
    "Housing development", "Infrastructure/facilities development", "Culture",
    "Technical assistance services", "Other",
]

EDUCATION = Literal[
    "Less than 9th grade", "Primary school", "Middle school", "High school",
    "Technical/Vocational degree", "Associate Degree", "Bachelors degree",
    "Bachelors degree / Honours degree", "Honours Degree", "Some graduate degree",
    "Masters Degree", "PhD",
]


class AcceleratorBenefits(BaseModel):
    """One survey question, seven items, ranked 1 (most important) to 7 (least).

    All seven are asked even though only two are high-importance features: a
    ranking with five items missing is not a ranking.
    """

    network: int = Field(ge=1, le=7, description="Network development")
    business_skills: int = Field(ge=1, le=7, description="Business skills development")
    mentorship: int = Field(ge=1, le=7, description="Mentorship from business experts")
    access_investors: int = Field(ge=1, le=7, description="Connections to investors or funders")
    direct_funding: int = Field(ge=1, le=7, description="Securing direct venture funding")
    access_entrepreneurs: int = Field(ge=1, le=7, description="Access to like-minded entrepreneurs")
    awareness_credibility: int = Field(ge=1, le=7, description="Awareness and credibility")

    def as_features(self) -> dict[str, float]:
        """Map to the column names the model was trained on."""
        return {
            "accel_ben_rank_network": float(self.network),
            "accel_ben_rank_business_skills": float(self.business_skills),
            "accel_ben_rank_mentorship": float(self.mentorship),
            "accel_ben_rank_access_investors": float(self.access_investors),
            "accel_ben_rank_direct_funding": float(self.direct_funding),
            "accel_ben_rank_access_entreprene": float(self.access_entrepreneurs),
            "accel_ben_rank_aware_cred": float(self.awareness_credibility),
        }


class FreeText(BaseModel):
    """The six written answers. The ranking model never sees these.

    They go to the reviewer, and to the interview service -- whose job is to pick
    each question from what the application leaves unresolved. With no written
    answers there is no claim to test.
    """

    what_you_make: str = Field(
        min_length=1,
        description="What is your company going to make? Describe your product and what it does or will do.",
    )
    why_this_idea: str = Field(
        min_length=1,
        description="Why did you pick this idea to work on? Do you have domain expertise in this area? "
                    "How do you know people need what you're making?",
    )
    how_you_make_money: str = Field(
        min_length=1,
        description="How do or will you make money? How much could you make?",
    )
    competitors: str = Field(
        min_length=1,
        description="Who are your competitors? What do you understand about your business that they don't?",
    )
    how_far_along: str = Field(
        min_length=1,
        description="How far along are you? Are people using your product?",
    )
    why_this_accelerator: str = Field(
        min_length=1,
        description="What convinced you to apply to this accelerator?",
    )


class ApplicationIn(BaseModel):
    """A submitted application.

    Financial figures are for the **prior calendar year**, in USD. GALI converts at
    the application year's mid-year rate; get this wrong and every number is
    quietly wrong.
    """

    venture_name: str = Field(min_length=1)
    answers: FreeText

    # venture
    info_legal_status: LEGAL_STATUS
    info_venture_country_hq: str = Field(
        min_length=2,
        description="Headquarter country, full name as GALI spells it, e.g. 'United States of America'",
    )
    info_sector: SECTORS
    info_has_website: int = Field(ge=0, le=1)

    # money, prior year, USD
    fins_revenues_m1: float = Field(ge=0)
    fins_revenues_sincefound: float = Field(ge=0)
    inv_outequity_sincefound: float = Field(ge=0)
    inv_ownmoney_sincefound: float = Field(ge=0)
    inv_totaldebt_m1: float = Field(ge=0)
    info_financial_goals: FINANCIAL_GOALS
    info_target_margin: Optional[MARGIN_BANDS] = None   # blank for ~1/3 of training rows

    # size
    fins_ft_employees_m1: int = Field(ge=0)
    fins_pt_employees_m1: float = Field(ge=0)

    # team. Education is a choice, unlike birthplace, but it tracks privilege --
    # flagged for the fairness pass, see docs/application-schema.md.
    found_additional_cnt: int = Field(ge=0)
    found_name2_education: Optional[EDUCATION] = None
    found_name3_education: Optional[EDUCATION] = None
    found_name2_prior_np: Optional[int] = Field(default=None, ge=0)

    accel_benefits: AcceleratorBenefits

    # Undecided until the ablation reports. Optional either way, so neither
    # answer forces a schema rewrite.
    fins_profit_m1: Optional[PROFIT_BANDS] = None

    def as_features(self) -> dict[str, object]:
        """Everything the model may read, by training-column name.

        The free-text answers and the venture name are deliberately absent.
        """
        skip = {"venture_name", "answers", "accel_benefits"}
        out: dict[str, object] = {
            k: v for k, v in self.model_dump().items() if k not in skip
        }
        out.update(self.accel_benefits.as_features())
        return out


class ApplicationOut(BaseModel):
    """What comes back. `score` is what the reviewer's queue shows."""

    id: str
    venture_name: str
    score: int = Field(ge=0, le=100, description="Survival probability, as a score out of 100")
    model_version: str = Field(
        description="Which trained model produced this score. A reviewer asking "
                    "'why did this venture rank 12th?' starts here."
    )
    created_at: str


class QueueRow(BaseModel):
    """One row of the reviewer's queue."""

    rank: int
    id: str
    venture_name: str
    score: int
    created_at: str
