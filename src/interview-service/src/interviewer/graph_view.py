"""Read-only graph views of exact saved revisions.

Edges project explicit stored references, never inferred semantic support. A
retrieved source is context, including when it contains private applicant text.
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy

LIMITS = [
    "This graph projects explicit records from the selected saved revision. It makes no model call or state change.",
    "Claims retain exact attributed quotes and provenance; being linked does not independently verify a statement.",
    "Supports and challenges are recorded interpretations. Neutral related_evidence links do not imply support.",
    "External guidance and retrieved passages inform questions or interpretations; they do not prove venture conditions. Private retrieval remains applicant-supplied context.",
    "Superseded claims and inactive interpretation edges are retained as history, not current support. A correction does not inherit a previous claim's interpretation.",
    "A focused view follows recorded relationships and may include broader conditional hypotheses. Other inquiry targets are omitted; original proposal context stays separate when unlinked.",
]


def _edge_id(source, relation, target, origin):
    payload = json.dumps([source, relation, target, origin], sort_keys=True, ensure_ascii=False)
    return "projected:" + hashlib.sha256(payload.encode()).hexdigest()[:24]


def _states(history, current, revision):
    if any(state.get("session_id") != current["session_id"] for state in history):
        raise ValueError("Graph history contains another session")
    states = {
        state["revision"]: state for state in history if state["revision"] <= current["revision"]
    }
    states[current["revision"]] = current
    selected = current["revision"] if revision is None else revision
    if isinstance(selected, bool) or not isinstance(selected, int) or selected not in states:
        raise ValueError("The exact requested graph revision is unavailable")
    return states, states[selected]


def _superseded(claims):
    result = {}
    for cid, claim in claims.items():
        pending, visited = list(claim.get("supersedes", [])), set()
        while pending:
            previous = pending.pop()
            if previous in visited:
                continue
            visited.add(previous)
            result.setdefault(previous, set()).add(cid)
            pending.extend(claims.get(previous, {}).get("supersedes", []))
    return {cid: sorted(replacements) for cid, replacements in result.items()}


def build_graph(history: list[dict], current: dict, revision=None, target_id=None) -> dict:
    states, snapshot = _states(history, current, revision)
    venture = snapshot.get("venture", {})
    targets = {t["target_id"]: t for t in snapshot.get("plan", {}).get("targets", [])}
    if target_id is not None and target_id not in targets:
        raise ValueError("Target is not present in the selected graph revision")
    claims = {c["claim_id"]: c for c in venture.get("claims", [])}
    conditions = {c["condition_id"]: c for c in venture.get("conditions", [])}
    hypotheses = {h["hypothesis_id"]: h for h in venture.get("hypotheses", [])}
    superseded = _superseded(claims)
    nodes, edges, limits = {}, {}, list(LIMITS)
    requirement_owner, question_owner = {}, {}
    original_claim_ids = {
        cid for cid, c in claims.items() if c.get("source_type") in {"application", "team_context"}
    }

    def node(identity, kind, label, status, group, record, *, active=True):
        if not identity:
            return
        if identity in nodes and nodes[identity]["kind"] != kind:
            raise ValueError("Saved graph contains an ambiguous cross-type node ID")
        nodes[identity] = {
            "id": identity,
            "kind": kind,
            "label": label,
            "status": status,
            "group": group,
            "record": record,
            "active": active,
        }

    def edge(
        source,
        relation,
        target,
        *,
        origin,
        basis="recorded_reference",
        qualification=None,
        source_refs=None,
        record=None,
        identity=None,
        active=True,
    ):
        if source not in nodes or target not in nodes:
            message = (
                f"A recorded {relation} edge references an unavailable endpoint and was omitted."
            )
            if message not in limits:
                limits.append(message)
            return
        active = (
            active
            and source not in superseded
            and (relation == "supersedes" or target not in superseded)
        )
        edge_record = {**(record or {}), "active": active}
        if not active:
            edge_record["graph_note"] = (
                "Historical or superseded relationship; do not treat as current support."
            )
        identity = identity or _edge_id(source, relation, target, origin)
        value = {
            "id": identity,
            "source": source,
            "target": target,
            "relation": relation,
            "basis": basis,
            "qualification": qualification
            or "Explicit saved reference; this link alone does not verify the venture.",
            "source_refs": source_refs or [],
            "record": edge_record,
            "active": active,
        }
        if identity in edges and edges[identity] != value:
            raise ValueError("Saved graph contains an ambiguous edge ID")
        edges[identity] = value

    for cid, claim in claims.items():
        node(
            cid,
            "claim",
            claim.get("statement") or claim["quote"],
            "superseded" if cid in superseded else "attributed",
            "venture",
            {**claim, "superseded_by": superseded.get(cid, [])},
            active=cid not in superseded,
        )
    for cid, condition in conditions.items():
        node(
            cid,
            "condition",
            condition["proposition"],
            condition.get("status", "unknown"),
            "venture",
            condition,
        )
    for hid, hypothesis in hypotheses.items():
        node(
            hid,
            "hypothesis",
            hypothesis["mechanism"],
            hypothesis.get("status", "conditional"),
            "venture",
            hypothesis,
        )
    mappings = {c["criterion_id"]: c for c in snapshot.get("criterion_map", [])}
    for criterion in snapshot.get("profile_snapshot", {}).get("criteria", []):
        cid = criterion["criterion_id"]
        assessment = mappings.get(cid)
        node(
            cid,
            "criterion",
            criterion.get("definition", cid),
            assessment.get("coverage", "unexplored") if assessment else "unexplored",
            "context",
            {**criterion, "assessment": assessment},
        )
    for tid, target in targets.items():
        node(
            tid,
            "target",
            target["case_specific_question"],
            target.get("disposition", "active"),
            "venture",
            target,
        )
        for requirement in target["resolution_contract"]["information_requirements"]:
            rid = requirement["requirement_id"]
            requirement_owner[rid] = tid
            node(
                rid,
                "information_requirement",
                requirement["information_need"],
                requirement.get("coverage", "unexplored"),
                "venture",
                {
                    **requirement,
                    "target_id": tid,
                    "contract_version": target["resolution_contract"].get("contract_version", 1),
                },
            )

    lookups = snapshot.get("lookups", [])
    chunks = {}
    for lookup in lookups:
        for chunk in lookup.get("chunks", []):
            cid = chunk["chunk_id"]
            # Reused chunks may have different retrieval scores; retain the
            # actual occurrences in lookups and the last saved occurrence here.
            chunks[cid] = chunk
    for cid, chunk in chunks.items():
        private = chunk.get("scope") == "venture_private"
        node(
            cid,
            "source",
            chunk.get("title") or chunk.get("text", cid),
            "retrieved_private_context" if private else "retrieved_context",
            "venture" if private else "context",
            chunk,
        )
    context_graph = snapshot.get("context_graph", {})
    for context in context_graph.get("nodes", []):
        node(
            context["node_id"],
            "context",
            context["text"],
            context.get("basis", "model_inference"),
            "context",
            context,
        )

    # Only recorded questions receive nodes. A planned candidate is not relabeled
    # as a released question, and no new entity identity is minted for this view.
    decisions = {d["decision_id"]: d for d in snapshot.get("decisions", [])}
    pending = snapshot.get("pending_question") or {}
    question_records = {
        t.get("question_id") or t.get("turn_id"): t
        for t in snapshot.get("transcript", [])
        if t.get("role") == "interviewer"
    }
    if pending.get("question_id"):
        question_records.setdefault(pending["question_id"], pending)
    answered = {
        t.get("question_id") for t in snapshot.get("transcript", []) if t.get("role") == "founder"
    }
    assessed_questions = {a.get("question_id") for a in snapshot.get("assessments", [])}
    for qid, question in question_records.items():
        if not qid:
            continue
        selected = (decisions.get(question.get("decision_id")) or {}).get("selected") or {}
        if (
            question.get("candidate_id")
            and selected.get("candidate_id") != question["candidate_id"]
        ):
            selected = {}  # Do not attach a different decision's target.
        detail = {**selected, **question}
        if pending.get("question_id") == qid:
            detail.update(pending)
        tid = detail.get("inquiry_target_id")
        if tid in targets:
            question_owner[qid] = tid
        status = (
            "answered"
            if qid in assessed_questions
            else "answered_unassessed"
            if qid in answered
            else "pending"
            if pending.get("question_id") == qid
            else "released"
        )
        node(
            qid,
            "question",
            detail.get("text", "Recorded interview question"),
            status,
            "venture",
            {
                "question": question,
                "selection": selected,
                "pending_record": pending if pending.get("question_id") == qid else None,
            },
        )

    for cid, claim in claims.items():
        for previous in claim.get("supersedes", []):
            # A supersession edge remains a factual lineage link even though its
            # older endpoint is inactive. Its source determines whether it is the
            # latest correction; historical chains remain visible.
            edge(cid, "supersedes", previous, origin="claim.supersedes", record=claim)
    for hid, hypothesis in hypotheses.items():
        for cid in hypothesis.get("condition_ids", []):
            edge(
                hid,
                "requires",
                cid,
                origin="hypothesis.condition_ids",
                record={"hypothesis_id": hid, "field": "condition_ids"},
            )
        for key, relation in (
            ("supporting_claim_ids", "supports"),
            ("challenging_claim_ids", "challenges"),
        ):
            for cid in hypothesis.get(key, []):
                edge(
                    cid,
                    relation,
                    hid,
                    origin=f"hypothesis.{key}",
                    basis="model_inference",
                    qualification="Explicit recorded hypothesis interpretation; the hypothesis remains conditional and evidence remains attributed.",
                    record={
                        "hypothesis_id": hid,
                        "field": key,
                        "hypothesis_status": hypothesis.get("status"),
                    },
                )

    assessments = snapshot.get("assessments", [])
    latest_relation = {}
    for index, assessment in enumerate(assessments):
        for relevance in assessment.get("condition_relevance", []):
            for cid in relevance.get("claim_ids", []):
                latest_relation[(cid, relevance["condition_id"])] = index
    specific_pairs = set()
    for index, assessment in enumerate(assessments):
        for relevance in assessment.get("condition_relevance", []):
            condition_id, relation = relevance["condition_id"], relevance["relation"]
            condition = conditions.get(condition_id, {})
            for cid in relevance.get("claim_ids", []):
                directional = relation in {"supports", "challenges", "mixed"}
                compatible = condition.get("status") in (
                    {"supported", "mixed"}
                    if relation == "supports"
                    else {"challenged", "mixed"}
                    if relation == "challenges"
                    else {"mixed"}
                )
                active = (
                    latest_relation[(cid, condition_id)] == index
                    and cid in condition.get("claim_ids", [])
                    and (compatible if directional else True)
                )
                if active and directional and cid not in superseded:
                    specific_pairs.add((cid, condition_id))
                edge(
                    cid,
                    relation,
                    condition_id,
                    origin=["assessment.condition_relevance", assessment.get("turn_id"), index],
                    basis="model_inference",
                    qualification=relevance.get("explanation")
                    or "Recorded answer interpretation; not independent verification.",
                    record={
                        "turn_id": assessment.get("turn_id"),
                        "question_id": assessment.get("question_id"),
                        "relevance": relevance,
                    },
                    active=active,
                )
    neutral_pairs = {
        (cid, condition_id)
        for condition_id, condition in conditions.items()
        for cid in condition.get("claim_ids", [])
    }
    neutral_pairs.update(
        (cid, condition_id)
        for cid, claim in claims.items()
        for condition_id in claim.get("condition_ids", [])
    )
    for cid, condition_id in sorted(neutral_pairs - specific_pairs):
        edge(
            cid,
            "related_evidence",
            condition_id,
            origin="claim_condition_reference",
            record={
                "claim_id": cid,
                "condition_id": condition_id,
                "in_condition_claim_ids": cid
                in conditions.get(condition_id, {}).get("claim_ids", []),
                "in_claim_condition_ids": condition_id
                in claims.get(cid, {}).get("condition_ids", []),
            },
        )

    for tid, target in targets.items():
        for key, relation in (
            ("criterion_ids", "addresses_criterion"),
            ("condition_ids", "tests_condition"),
            ("hypothesis_ids", "tests_hypothesis"),
        ):
            for identity in target.get(key, []):
                edge(
                    tid,
                    relation,
                    identity,
                    origin=f"target.{key}",
                    record={"target_id": tid, "field": key},
                )
        for cid in target.get("relevant_claim_ids", []):
            edge(
                cid,
                "related_evidence",
                tid,
                origin="target.relevant_claim_ids",
                record={"target_id": tid, "field": "relevant_claim_ids"},
            )
        for requirement in target["resolution_contract"]["information_requirements"]:
            rid = requirement["requirement_id"]
            edge(
                tid,
                "specifies_need",
                rid,
                origin="target.information_requirements",
                record={"target_id": tid, "requirement_id": rid},
            )
            for cid in requirement.get("condition_ids", []):
                edge(
                    rid,
                    "requires",
                    cid,
                    origin="requirement.condition_ids",
                    record={"requirement_id": rid, "field": "condition_ids"},
                )
            for cid in requirement.get("linked_claim_ids", []):
                edge(
                    cid,
                    "addresses_requirement",
                    rid,
                    origin="requirement.linked_claim_ids",
                    qualification="Recorded evidence link; consult requirement coverage and adequacy checks before treating the information as sufficient.",
                    record={"requirement_id": rid, "coverage": requirement.get("coverage")},
                )

    allowed_context = {
        "depends_on": {("context", "context")},
        "distinguished_from": {("context", "context")},
        "supported_by_source": {("context", "source")},
        "informs_target": {("context", "target")},
        "informs_interpretation": {("context", "condition")},
    }
    context_triples = set()
    for item in context_graph.get("edges", []):
        source, target, relation = item["source_id"], item["target_id"], item["relation"]
        pair = (nodes.get(source, {}).get("kind"), nodes.get(target, {}).get("kind"))
        if source in nodes and target in nodes and pair not in allowed_context.get(relation, set()):
            raise ValueError(
                "Invalid recorded context edge; context cannot prove venture conditions"
            )
        context_triples.add((source, relation, target))
        edge(
            source,
            relation,
            target,
            identity=item["edge_id"],
            origin="context_graph.edges",
            basis=item.get("basis", "model_inference"),
            qualification=item.get("qualification"),
            source_refs=item.get("source_refs", []),
            record=item,
        )
        for cid in item.get("source_refs", []):
            if (source, "supported_by_source", cid) not in context_triples:
                edge(
                    source,
                    "cites",
                    cid,
                    origin=["context_edge.source_refs", item["edge_id"]],
                    basis="recorded_reference",
                    source_refs=[cid],
                    qualification="Source cited by the recorded context relationship; not company evidence.",
                    record={"edge_id": item["edge_id"], "field": "source_refs"},
                )
    for context in context_graph.get("nodes", []):
        for cid in context.get("source_chunk_ids", []):
            if (context["node_id"], "supported_by_source", cid) not in context_triples:
                edge(
                    context["node_id"],
                    "supported_by_source",
                    cid,
                    origin="context.source_chunk_ids",
                    basis=context.get("basis", "model_inference"),
                    source_refs=[cid],
                    qualification=context.get("qualification")
                    or "Context citation only; not company evidence.",
                    record={"node_id": context["node_id"], "field": "source_chunk_ids"},
                )
    for index, lookup in enumerate(lookups):
        for chunk in lookup.get("chunks", []):
            for endpoint in [*lookup.get("target_ids", []), *lookup.get("condition_ids", [])]:
                edge(
                    chunk["chunk_id"],
                    "retrieved_for",
                    endpoint,
                    origin=["lookup", index],
                    basis="retrieval_result",
                    source_refs=[chunk["chunk_id"]],
                    qualification="Retrieved for this saved query and scope; retrieval is not verification or support.",
                    record={
                        "lookup_index": index,
                        "query": lookup.get("query"),
                        "route": lookup.get("route"),
                        "filters": lookup.get("filters", {}),
                    },
                )
    for qid, tid in question_owner.items():
        edge(
            qid,
            "asks_about",
            tid,
            origin="question.inquiry_target_id",
            record={"question_id": qid, "target_id": tid},
        )
        question_record = nodes[qid]["record"]
        detail = question_record.get("pending_record") or question_record.get("selection") or {}
        for cid in detail.get("source_chunk_ids", []):
            edge(
                qid,
                "context_reference",
                cid,
                origin="question.source_chunk_ids",
                source_refs=[cid],
                record={"question_id": qid, "field": "source_chunk_ids"},
            )

    if target_id is not None:
        selected, pending_ids = {target_id}, [target_id]
        adjacency = {}
        for item in edges.values():
            adjacency.setdefault(item["source"], []).append(item["target"])
            adjacency.setdefault(item["target"], []).append(item["source"])
        while pending_ids:
            identity = pending_ids.pop()
            kind = nodes[identity]["kind"]
            if kind in {"criterion", "source"}:
                continue  # Shared criteria/passages must not pull in the whole graph.
            for linked in adjacency.get(identity, []):
                linked_kind = nodes[linked]["kind"]
                if linked_kind == "target" and linked != target_id:
                    continue
                if (
                    linked_kind == "information_requirement"
                    and requirement_owner.get(linked) != target_id
                ):
                    continue
                if linked_kind == "question" and question_owner.get(linked) != target_id:
                    continue
                if linked not in selected:
                    selected.add(linked)
                    pending_ids.append(linked)
        # Preserve unlinked proposal context as separate nodes, without inventing
        # any target, hypothesis, or support relationship for it.
        related = set(selected)
        selected.update(original_claim_ids)
        changed = True
        while changed:
            changed = False
            for item in edges.values():
                if item["relation"] == "supersedes" and {item["source"], item["target"]} & selected:
                    additions = {item["source"], item["target"]} - selected
                    if additions:
                        selected.update(additions)
                        changed = True
        for cid in (selected - related) & set(claims):
            nodes[cid] = {
                **nodes[cid],
                "record": {
                    **nodes[cid]["record"],
                    "graph_note": "Original applicant material displayed separately; no relationship to the focused target is asserted.",
                },
            }
        nodes = {identity: value for identity, value in nodes.items() if identity in selected}
        edges = {
            identity: value
            for identity, value in edges.items()
            if value["source"] in selected and value["target"] in selected
        }
        visible_sources = {
            identity for identity, value in nodes.items() if value["kind"] == "source"
        }
        lookups = [
            lookup
            for lookup in lookups
            if target_id in lookup.get("target_ids", [])
            or any(chunk["chunk_id"] in visible_sources for chunk in lookup.get("chunks", []))
        ]

    result = {
        "schema_version": "1.0.0",
        "session_id": current["session_id"],
        "as_of_revision": snapshot["revision"],
        "current_revision": current["revision"],
        "status": snapshot.get("status"),
        "mode": snapshot.get("mode"),
        "focus_target_id": target_id,
        "revisions": [
            {
                "revision": r,
                "status": states[r].get("status"),
                "label": f"Revision {r} · {states[r].get('status', 'unknown')} · turn {states[r].get('turn_count', 0)}",
                "created_at": states[r].get("updated_at") or states[r].get("created_at"),
            }
            for r in sorted(states)
        ],
        "nodes": list(nodes.values()),
        "edges": list(edges.values()),
        "targets": [
            {"target_id": tid, "question": target["case_specific_question"]}
            for tid, target in targets.items()
        ],
        "lookups": lookups,
        "limits": limits,
    }
    return deepcopy(result)
