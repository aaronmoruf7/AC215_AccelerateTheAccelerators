"""Evidence-first requirement assessment, independent of proposed coverage.

The request intentionally excludes proposed statuses, graph interpretations and
review verdicts. Validation checks completeness and citation scope, not meaning.
"""

import hashlib
import json
import re
from copy import deepcopy
from typing import Literal

from pydantic import Field, ValidationError

from .models import Record


class RequirementEvidenceResult(Record):
    requirement_id: str
    sufficiency: Literal["sufficient", "partial", "unavailable", "not_applicable"]
    evidence_ids: list[str] = Field(default_factory=list)
    required_observation: str = Field(min_length=1)
    observed_evidence: str = Field(min_length=1)
    remaining_gap: str


class RequirementEvidenceAssessment(Record):
    requirements: list[RequirementEvidenceResult] = Field(default_factory=list)


QUOTE_FIELDS = (
    "claim_id",
    "quote",
    "source_id",
    "source_type",
    "provenance",
    "period",
    "units",
    "supersedes",
)


def build_requirement_evidence_request(session: dict, proposal: dict) -> dict:
    """Return source material and contract needs, without the proposed verdict.

    Requirement definitions come from canonical obligations. Source claims are
    shared once, with each requirement identifying its related evidence. The
    optional preview supplies only the owning question and accepted uncertainty.
    """
    if not isinstance(proposal.get("review_obligations"), list):
        raise ValueError("Requirement assessment needs canonical review_obligations")
    requirements, evidence = [], {}
    owner_by_requirement = {}
    for state in (session, proposal.get("preview") or {}):
        for target in (state.get("plan") or {}).get("targets", []):
            contract = target.get("resolution_contract") or {}
            for row in contract.get("information_requirements", []):
                owner_by_requirement[row["requirement_id"]] = {
                    "question": target["case_specific_question"],
                    "accepted_uncertainty": deepcopy(contract.get("accepted_uncertainty", [])),
                }
    seen = set()
    for obligation in proposal["review_obligations"]:
        if obligation.get("kind") != "requirement" or obligation.get("after") is None:
            continue
        row = obligation["after"]
        identity = row["requirement_id"]
        if identity in seen:
            raise ValueError("Duplicate requirement obligation")
        seen.add(identity)
        related_ids = []
        for claim in obligation.get("evidence", []):
            cid = claim["claim_id"]
            source = {key: deepcopy(claim[key]) for key in QUOTE_FIELDS if key in claim}
            source["active"] = claim.get("active", True)
            source["evidence_role"] = (
                "current_attributed_report" if source["active"] else "superseded_history"
            )
            if cid in evidence and evidence[cid] != source:
                raise ValueError("Conflicting versions of the same evidence claim")
            evidence[cid] = source
            if cid not in related_ids:
                related_ids.append(cid)
        owner = owner_by_requirement.get(identity, {})
        requirements.append(
            {
                "requirement_id": identity,
                "information_need": row["information_need"],
                "acceptable_evidence_forms": deepcopy(row.get("acceptable_evidence_forms", [])),
                "accepted_uncertainty": owner.get("accepted_uncertainty", []),
                "question": owner.get("question", ""),
                "evidence_ids": related_ids,
            }
        )
    latest = session.get("processing_answer")
    if not latest:
        latest = next(
            (
                row
                for row in reversed(session.get("transcript", []))
                if row.get("role") == "founder"
            ),
            None,
        )
    return {
        "schema_version": "requirement_evidence_v1",
        "requirements": requirements,
        "evidence": list(evidence.values()),
        "source_materials": {
            "application": {"source_id": "application", "text": session.get("application", "")},
            "team_context": {"source_id": "team_context", "text": session.get("team_context", "")},
            "latest_answer": {"source_id": latest["turn_id"], "text": latest["text"]}
            if latest
            else None,
        },
    }


def validate_requirement_assessment(request: dict, result: dict) -> list[dict]:
    """Return contract issues for missing, malformed or unsupported references."""
    issues = []

    def fail(identity, message, change):
        issues.append(
            {"kind": "contract", "record_id": identity, "issue": message, "required_change": change}
        )

    try:
        typed = RequirementEvidenceAssessment.model_validate(result).model_dump()
    except (ValidationError, TypeError):
        fail(
            None,
            "Malformed requirement evidence assessment",
            "Return one typed evidence assessment for each supplied requirement.",
        )
        return issues
    requirements = {row["requirement_id"]: row for row in request["requirements"]}
    if len(requirements) != len(request["requirements"]):
        raise ValueError("Duplicate request requirement IDs")
    evidence = {row["claim_id"]: row for row in request["evidence"]}
    active = {identity for identity, row in evidence.items() if row.get("active")}
    seen = set()
    for row in typed["requirements"]:
        identity = row["requirement_id"]
        if identity not in requirements or identity in seen:
            fail(
                identity,
                "Unknown or duplicate requirement assessment",
                "Assess each supplied requirement ID exactly once.",
            )
            continue
        seen.add(identity)
        if not row["required_observation"].strip() or not row["observed_evidence"].strip():
            fail(
                identity,
                "Empty evidence assessment rationale",
                "State both what the requirement needs and what the supplied evidence establishes.",
            )
        linked = set(row["evidence_ids"])
        scoped = set(requirements[identity]["evidence_ids"])
        if (
            len(linked) != len(row["evidence_ids"])
            or not linked <= scoped
            or not linked <= evidence.keys()
        ):
            fail(
                identity,
                "Unknown, unrelated or duplicate evidence citation",
                "Use only the exact related claim IDs supplied for this requirement.",
            )
        if row["sufficiency"] in {"sufficient", "unavailable"} and not linked <= active:
            fail(
                identity,
                "Historical evidence cannot establish a current sufficiency judgment",
                "Use current related evidence; retain superseded claims only as correction history.",
            )
        if row["sufficiency"] == "sufficient" and not linked:
            fail(
                identity,
                "Sufficient evidence requires current attributed references",
                "Identify actual current related evidence satisfying this requirement.",
            )
        if row["sufficiency"] in {"partial", "unavailable"} and not row["remaining_gap"].strip():
            fail(
                identity,
                "An incomplete assessment must preserve the remaining gap",
                "State the specific missing observation without changing the sufficiency judgment.",
            )
    for identity in sorted(requirements.keys() - seen):
        fail(
            identity,
            "Requirement evidence assessment is missing",
            "Assess this requirement before reviewing proposed coverage.",
        )
    return issues


def compare_requirement_assessment(obligations: list[dict], assessment: dict) -> list[dict]:
    """Reject coverage stronger than, or inconsistent with, the separate judgment.

    An unexplored flag can conservatively remain unexplored. Partial may remain
    partial even if sufficient evidence exists. This comparison never classifies
    evidence text itself and should follow validate_requirement_assessment.
    """
    judgments = {row["requirement_id"]: row for row in assessment.get("requirements", [])}
    issues = []
    allowed = {
        "captured": {"sufficient"},
        "partial": {"partial", "sufficient"},
        "unavailable": {"unavailable"},
        "not_applicable": {"not_applicable"},
    }
    for obligation in obligations:
        if obligation.get("kind") != "requirement" or obligation.get("after") is None:
            continue
        identity = obligation["after"]["requirement_id"]
        row = judgments.get(identity)
        if row is None:
            issues.append(
                {
                    "kind": "contract",
                    "record_id": identity,
                    "issue": "Independent requirement assessment is missing",
                    "required_change": "Obtain a validated assessment before accepting the proposed coverage.",
                }
            )
            continue
        proposed = obligation.get("asserted_coverage")
        if proposed in allowed and row["sufficiency"] not in allowed[proposed]:
            issues.append(
                {
                    "kind": "judgment",
                    "record_id": identity,
                    "issue": f"Proposed {proposed} coverage disagrees with evidence-first assessment {row['sufficiency']}",
                    "required_change": (
                        "Revise proposed coverage without inventing evidence or changing the assessment. "
                        "Assessor sufficiency 'unavailable' can mean the source is silent: keep coverage "
                        "unexplored for an unasked/unreported topic. Coverage 'unavailable' needs an "
                        "attributed claim establishing absence, inability or decline. Preserve the gap. "
                        if row["sufficiency"] == "unavailable" else
                        "Revise proposed coverage to reflect the independently assessed evidence; "
                        "do not change the assessment to obtain acceptance. "
                    ) + ("Missing observation: " + row["remaining_gap"] if row["remaining_gap"] else ""),
                }
            )
    return issues


def _request_identities(request: dict):
    """Content identities retain source identity and the supersession topology."""
    evidence_rows = request["evidence"]
    requirements = request["requirements"]
    if not isinstance(evidence_rows, list) or not isinstance(requirements, list):
        raise ValueError("Request collections must be lists")
    evidence = {row["claim_id"]: row for row in evidence_rows}
    if len(evidence) != len(evidence_rows):
        raise ValueError("Duplicate claim IDs")
    signatures, visiting = {}, set()

    def digest(value):
        return hashlib.sha256(
            json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()

    def claim_signature(identity):
        if identity in signatures:
            return signatures[identity]
        if identity in visiting or identity not in evidence:
            raise ValueError("Cyclic or unresolved supersession")
        visiting.add(identity)
        row = evidence[identity]
        if not all(
            isinstance(row[key], str)
            for key in ("claim_id", "source_id", "source_type", "quote", "provenance")
        ):
            raise ValueError("Malformed evidence identity")
        if not isinstance(row["active"], bool):
            raise ValueError("Missing active/history evidence state")
        parents = row.get("supersedes", [])
        if not isinstance(parents, list) or len(set(parents)) != len(parents):
            raise ValueError("Malformed supersession")
        content = {
            key: value for key, value in row.items() if key not in {"claim_id", "supersedes"}
        }
        content["supersedes"] = sorted(claim_signature(parent) for parent in parents)
        signatures[identity] = digest(content)
        visiting.remove(identity)
        return signatures[identity]

    for identity in evidence:
        claim_signature(identity)
    if len(set(signatures.values())) != len(signatures):
        raise ValueError("Ambiguous equivalent claims")
    requirement_signatures = {}
    for row in requirements:
        identity = row["requirement_id"]
        if not isinstance(identity, str) or identity in requirement_signatures:
            raise ValueError("Malformed or duplicate requirement ID")
        for key in ("information_need", "question"):
            if not isinstance(row[key], str):
                raise ValueError("Malformed requirement definition")
        references = row["evidence_ids"]
        if not isinstance(references, list) or len(set(references)) != len(references):
            raise ValueError("Malformed requirement evidence references")
        content = {
            key: value
            for key, value in row.items()
            if key not in {"requirement_id", "evidence_ids"}
        }
        content["evidence_ids"] = sorted(signatures[cid] for cid in references)
        requirement_signatures[identity] = digest(content)
    if len(set(requirement_signatures.values())) != len(requirement_signatures):
        raise ValueError("Ambiguous equivalent requirements")
    return signatures, requirement_signatures


def reuse_requirement_assessment(
    prior_request: dict, prior_assessment: dict, new_request: dict
) -> dict | None:
    """Rebind a validated judgment only when sources and contract are identical.

    Generated claim/requirement IDs may differ. Any ambiguous mapping, malformed
    input, changed content or unresolved supersession returns None. This helper
    does not authorize another model attempt; the caller owns that decision and
    should record why a prior assessment was not reused.
    """
    try:
        if {k: v for k, v in prior_request.items() if k not in {"evidence", "requirements"}} != {
            k: v for k, v in new_request.items() if k not in {"evidence", "requirements"}
        }:
            return None
        if validate_requirement_assessment(prior_request, prior_assessment):
            return None
        old_claims, old_requirements = _request_identities(prior_request)
        new_claims, new_requirements = _request_identities(new_request)
        if set(old_claims.values()) != set(new_claims.values()) or set(
            old_requirements.values()
        ) != set(new_requirements.values()):
            return None
        claim_lookup = {signature: identity for identity, signature in new_claims.items()}
        requirement_lookup = {
            signature: identity for identity, signature in new_requirements.items()
        }
        rebind = {identity: claim_lookup[signature] for identity, signature in old_claims.items()}
        rebind.update(
            {
                identity: requirement_lookup[signature]
                for identity, signature in old_requirements.items()
            }
        )
        changed_ids = {old: new for old, new in rebind.items() if old != new}

        # Never reinterpret text that was actually present in a founder source.
        # Only generated explanation references may be rebound after the exact,
        # bijective source/contract match above.
        def source_strings(value):
            if isinstance(value, str):
                yield value
            elif isinstance(value, dict):
                for item in value.values():
                    yield from source_strings(item)
            elif isinstance(value, list):
                for item in value:
                    yield from source_strings(item)

        source_text = [
            *source_strings(prior_request.get("source_materials", {})),
            *(row["quote"] for row in prior_request["evidence"]),
        ]
        if any(old in text for old in changed_ids for text in source_text):
            return None
        if changed_ids:
            alternatives = "|".join(
                re.escape(identity) for identity in sorted(changed_ids, key=len, reverse=True)
            )
            # Dotted/path/namespace identifiers are treated conservatively as
            # larger tokens. A terminal sentence period remains punctuation.
            token_pattern = re.compile(r"(?<![\w:/.-])(?:" + alternatives + r")(?![\w:/-]|\.[\w])")
        else:
            token_pattern = None
        result = deepcopy(prior_assessment)
        rows = {}
        for row in result["requirements"]:
            for field in ("required_observation", "observed_evidence", "remaining_gap"):
                if token_pattern:
                    text = row[field]
                    matches = list(token_pattern.finditer(text))
                    spans = {(match.start(), match.end()) for match in matches}
                    for old in changed_ids:
                        if any(
                            (match.start(), match.end()) not in spans
                            for match in re.finditer(re.escape(old), text)
                        ):
                            return None
                    # One simultaneous substitution prevents A->B->A swaps
                    # from chaining or altering a newly substituted token.
                    row[field] = token_pattern.sub(lambda match: changed_ids[match.group()], text)
            row["requirement_id"] = rebind[row["requirement_id"]]
            row["evidence_ids"] = [rebind[identity] for identity in row["evidence_ids"]]
            rows[row["requirement_id"]] = row
        result["requirements"] = [
            rows[row["requirement_id"]] for row in new_request["requirements"]
        ]
        if validate_requirement_assessment(new_request, result):
            return None
        return result
    except (KeyError, TypeError, ValueError, RecursionError):
        return None
