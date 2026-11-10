"""Fixtures for the API tests.

The fast gate has to stay fast and depend on nothing outside the repository, so
nothing here touches a real model, a real database, or a network. A test that can
go red while our code is fine teaches people to ignore red.
"""

import sys
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import api  # noqa: E402
import store  # noqa: E402
from scoring import Scorer  # noqa: E402

FEATURES = [
    "info_legal_status", "info_sector", "fins_revenues_m1", "fins_ft_employees_m1",
]


class StandIn:
    """A model-shaped object that returns a fixed probability.

    Deliberately not a trained model. Random or fixed weights establish nothing
    about answer quality, so these tests assert the response's *shape* -- that a
    score comes back, that it is in range, that bad input is refused -- and never
    that a score is correct. Checking whether the answers are any good is a
    different job, done against a real model, offline.
    """

    def __init__(self, probability: float = 0.42):
        self.probability = probability

    def predict_proba(self, frame):
        assert list(frame.columns) == FEATURES, "model was handed the wrong columns"
        assert len(frame) == 1, "one application at a time"
        return np.array([[1 - self.probability, self.probability]])


@pytest.fixture(scope="session")
def stand_in() -> Scorer:
    """Built once for the whole session -- it is the same object every time."""
    return Scorer(
        model=StandIn(),
        feature_order=FEATURES,
        categories={"info_legal_status": ["For-profit company", "Nonprofit"]},
        variant="stand-in",
    )


@pytest.fixture
def client(stand_in, tmp_path):
    """A client over a database that exists only for this test.

    Per-test, not per-session: one test's rows must not change another's queue.
    """
    engine = store.engine_for(f"sqlite:///{tmp_path/'test.db'}")
    store.create_all(engine)
    with TestClient(api.app) as c:
        # Inside the context, not before it: entering TestClient runs the app's
        # startup hook, which would otherwise replace these with the real engine
        # and a model load that has no business happening in the fast gate.
        api.state["engine"] = engine
        api.state["scorer"] = stand_in
        yield c
    api.state.clear()


@pytest.fixture
def application() -> dict:
    """A complete, valid application. Tests copy it and break one field."""
    return {
        "venture_name": "Solar Kiosk Collective",
        "answers": {
            "what_you_make": "Solar charging kiosks for market traders.",
            "why_this_idea": "We ran three market stalls for six years.",
            "how_you_make_money": "Pay-per-charge, plus monthly trader subscriptions.",
            "competitors": "Diesel generator rental; we are cheaper after four months.",
            "how_far_along": "Fourteen kiosks live; eleven of the fourteen traders renewed.",
            "why_this_accelerator": "We need help with distribution, not with product.",
        },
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
        "found_name2_education": "Bachelors degree",
        "found_name3_education": None,
        "found_name2_prior_np": 0,
        "accel_benefits": {
            "network": 2, "business_skills": 4, "mentorship": 5,
            "access_investors": 3, "direct_funding": 1,
            "access_entrepreneurs": 7, "awareness_credibility": 6,
        },
        "fins_profit_m1": "0% - 5%",
    }
