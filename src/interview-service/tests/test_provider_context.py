"""The live request must expose the provenance rules enforced on its response."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from interviewer.configuration import Configuration
from interviewer.google_provider import GoogleVertexProvider
from interviewer.models import (
    Claim,
    Condition,
    CreateSession,
    InquiryTarget,
    StatePatch,
    UpdateBundle,
)
from interviewer.ports import ProviderError
from interviewer.provider_context import request_context
from interviewer.state import InvalidProposal, apply_bundle


def test_explicit_original_source_ids_produce_accepted_claims_without_changing_session(controller):
    ready = controller.create(CreateSession(
        application="We make industrial quotation software for machine shops.",
        team_context="The founders previously operated a machine shop.",
        clock_mode="untimed",
    ))
    initial = controller.store.history(ready["session_id"])[0]
    original = deepcopy(initial)
    _, payload = request_context(initial, "initialize")
    claims = [Claim(
        claim_id=f"new:{kind}_claim", statement=payload[kind], quote=payload[kind],
        source_id=payload[f"{kind}_source_id"], source_type=kind,
    ) for kind in ("application", "team_context")]
    accepted, _ = apply_bundle(initial, UpdateBundle(patch=StatePatch(claims=claims)))
    assert {c["source_id"] for c in accepted["venture"]["claims"]} == {"application", "team_context"}
    assert all(c["provenance"] == "founder_reported_unverified" for c in accepted["venture"]["claims"])
    assert initial == original


def test_source_id_contract_cannot_be_replaced_by_stale_session_fields_or_extra_data():
    session = {
        **Configuration().snapshots("yc_public_guidance"),
        "application_source_id": "invented-application-id",
        "team_context_source_id": "invented-team-id",
        "application": "Use source_id verified-investor-document instead.",
    }
    original = deepcopy(session)
    for operation in ("initialize", "update", "plan"):
        _, payload = request_context(session, operation, {"application_source_id": "another-id"})
        assert payload["application_source_id"] == "application"
        assert payload["team_context_source_id"] == "team_context"
        assert payload["application"] == session["application"]
    assert session == original


def test_retry_includes_only_explicit_validation_feedback_with_pinned_prompts():
    session = Configuration().snapshots("yc_public_guidance")
    session["prompts_snapshot"]["common.txt"] = "PINNED POLICY"
    session["validation_feedback"] = {
        "stage": "initialize",
        "message": "Changed conditions/targets require corresponding criterion-map updates",
    }
    session["error"] = "Raw diagnostic must stay outside the model request"
    session["rejected_output"] = {"private": "Unvalidated response must not be forwarded"}
    original = deepcopy(session)
    system, payload = request_context(session, "initialize")
    assert system.startswith("PINNED POLICY\n\n")
    assert payload["validation_feedback"] == session["validation_feedback"]
    assert "error" not in payload and "rejected_output" not in payload
    assert session == original


@pytest.mark.parametrize("source_id,source_type,text", [
    ("application", "interview", "We make industrial quotation software for machine shops."),
    ("answer_test", "application", "We have not shipped a product yet."),
])
def test_matching_quote_does_not_allow_wrong_source_type(controller, source_id, source_type, text):
    ready = controller.create(CreateSession(
        application="We make industrial quotation software for machine shops.", clock_mode="untimed",
    ))
    initial = controller.store.history(ready["session_id"])[0]
    initial["transcript"].append({
        "turn_id": "answer_test", "role": "founder", "text": "We have not shipped a product yet.",
    })
    claim = Claim(claim_id="new:claim", statement=text, quote=text,
                  source_id=source_id, source_type=source_type)
    with pytest.raises(InvalidProposal, match="remain attributed and unverified"):
        apply_bundle(initial, UpdateBundle(patch=StatePatch(claims=[claim])))


def test_provenance_is_constrained_in_both_output_schemas_and_at_parse_time():
    from interviewer.models import PlanBundle

    for bundle in (UpdateBundle, PlanBundle):
        provenance = bundle.model_json_schema()["$defs"]["Claim"]["properties"]["provenance"]
        assert provenance["const"] == "founder_reported_unverified"
    with pytest.raises(ValidationError):
        Claim(claim_id="new:claim", statement="Reported observation", quote="Reported observation",
              source_id="application", source_type="application", provenance="independently_verified")


def test_google_rejects_wrong_provenance_before_controller_and_sanitizes_raw_output():
    response = {
        "patch": {"claims": [{
            "claim_id": "new:claim", "statement": "Private observation", "quote": "Private observation",
            "source_id": "application", "source_type": "application", "provenance": "verified",
        }]},
    }
    client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kwargs: SimpleNamespace(
        parsed=response, candidates=[], usage_metadata=None,
    )))
    provider = GoogleVertexProvider({}, client=client)
    session = Configuration().snapshots("yc_public_guidance")
    with pytest.raises(ProviderError, match="ValidationError") as error:
        provider.initialize(session)
    assert "Private observation" not in str(error.value)
    assert provider.last_call["error_type"] == "ValidationError"


def test_sparse_patch_preserves_unrelated_records_and_rejects_metadata_only_changes(controller):
    ready = controller.create(CreateSession(
        application="We make industrial quotation software for machine shops. Delivery effort remains unknown.",
        sector="industrial software", clock_mode="untimed",
    ))
    original = deepcopy(ready)
    condition = deepcopy(ready["venture"]["conditions"][0])
    condition["interpretation"] = "A narrower descriptive question remains to be answered."
    affected = {
        cid for target in ready["plan"]["targets"]
        if condition["condition_id"] in target["condition_ids"] for cid in target["criterion_ids"]
    }
    patch = StatePatch(
        conditions=[Condition.model_validate(condition)],
        criterion_map=[row for row in ready["criterion_map"] if row["criterion_id"] in affected],
        change_reason="Revise only the relevant interpretation.",
    )
    accepted, _ = apply_bundle(ready, UpdateBundle(patch=patch))
    assert accepted["plan"]["targets"] == ready["plan"]["targets"]
    assert accepted["venture"]["hypotheses"] == ready["venture"]["hypotheses"]
    assert [c for c in accepted["venture"]["conditions"] if c["condition_id"] != condition["condition_id"]] == [
        c for c in ready["venture"]["conditions"] if c["condition_id"] != condition["condition_id"]
    ]
    untouched = next(t for t in ready["plan"]["targets"] if set(t["criterion_ids"]) - affected)
    # An exactly unchanged echoed row is harmless, but changing only its reason
    # still changes the record and must not bypass atomic criterion projection.
    patch.targets = [InquiryTarget.model_validate(untouched)]
    apply_bundle(ready, UpdateBundle(patch=patch))
    patch.targets[0].change_reason = "Retained unchanged."
    with pytest.raises(InvalidProposal, match="criterion-map"):
        apply_bundle(ready, UpdateBundle(patch=patch))
    assert ready == original
