"""Run synthetic development demonstrations and export inspectable pipeline evidence.

Not held-out evaluation, human expert labels, or evidence of live model quality.
Source collection is deliberately separate; this script never browses during an interview.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from uuid import uuid4

from interviewer.configuration import ROOT, Configuration, digest
from interviewer.controller import InterviewController, project_criteria
from interviewer.models import AnswerRequest, CreateSession
from interviewer.providers import create_provider
from interviewer.retrieval import RetrievalService
from interviewer.storage import create_store

CASES = [
    {
        "name": "industrial_positive",
        "sector": "industrial software",
        "stage": "early pilots",
        "application": "We make industrial quotation software for machine shops. Across two installations, delivery fell from six weeks with two staff to two weeks with six staff. We do not yet know whether calendar speed means reusable learning.",
        "answer": "We reused the same connector on three comparable projects. Logged engineering work fell from 80 hours to 20 hours. Scope was comparable and the logs can be supplied later.",
        "expected": "closed_for_now",
    },
    {
        "name": "industrial_negative",
        "sector": "industrial software",
        "stage": "early pilots",
        "application": "We make industrial quotation software. Calendar delivery fell from six weeks with two staff to two weeks with six staff; evidence about reusable assets needs to be investigated.",
        "answer": "Every installation remains bespoke and no components have transferred to another customer.",
        "expected": "closed_for_now",
    },
    {
        "name": "industrial_unavailable",
        "sector": "industrial software",
        "stage": "early pilots",
        "application": "We make industrial quotation software. Delivery fell from six weeks with two staff to two weeks with six staff; the cause is uncertain.",
        "answer": "We do not know the actual effort and cannot supply a concrete reuse example during this interview.",
        "expected": "parked",
    },
    {
        "name": "preclinical_biotech",
        "sector": "biotech",
        "stage": "preclinical",
        "application": "We are developing a therapeutic candidate with encouraging animal observations. The company has no sales and has not studied people. We need to characterize the experimental comparison.",
        "answer": "In the preclinical mouse experiment, a treated group improved against the vehicle control on the selected assay. We have no human efficacy evidence; people have not been studied.",
        "expected": "closed_for_now",
    },
    {
        "name": "hardware_correction",
        "sector": "consumer hardware",
        "stage": "prototype",
        "application": "We build a countertop water sensor. We have a working prototype and report 5,000 sold. Manufacturing and delivery are the next steps.",
        "answer": "Correction: the 5,000 are refundable preorders. Zero units have shipped or been delivered; the prototype is not yet in production.",
        "expected": "closed_for_now",
    },
]

FOLLOWUPS = {
    "problem_value": "We interviewed three machine-shop operators. Their manual quotation workflow causes a specific time problem: copying measurements into spreadsheets before estimating each job.",
    "execution_capability": "Our team built the first working prototype. I led the integration work and our second founder owns the next customer pilot.",
    "opportunity_conditions": "If the same connector can transfer to adjacent shops, we could expand into job planning. We would test demand with customer interviews and a paid workflow pilot first.",
    "critical_dependency": "The next obstacle is access to a supplier interface. We will test the integration in a sandbox and decide whether to proceed based on error rates.",
    "program_milestone": "Within three months we aim to complete three pilot deployments, with completion defined as an operator producing a quotation using each installation.",
    "resource_fit": "An introduction to machine-shop customers would help recruit the pilot users needed to test the milestone.",
}


def save(path, payload):
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def run(out: Path, *, retrieval=None, database_url=None):
    out.mkdir(parents=True, exist_ok=True)
    url = database_url or f"sqlite:///{ROOT}/data/runtime/evidence-{uuid4().hex[:8]}.sqlite"
    if retrieval is None:
        retrieval = RetrievalService(url, "hash")
        ingestion = {
            "originals": retrieval.ingest_snapshots(),
            "cards": retrieval.ingest_cards(),
            "backend": retrieval.info,
        }
    else:
        ingestion = {"backend": retrieval.info, "uses_prepared_index": True}
    config = Configuration()
    ctl = InterviewController(create_store(url), retrieval, config, create_provider, "demo")
    checks, sessions = [], {}
    for case in CASES:
        state = ctl.create(
            CreateSession(
                application=case["application"],
                sector=case["sector"],
                stage=case["stage"],
                clock_mode="untimed",
            )
        )
        if state["status"] != "ready":
            raise RuntimeError(state["error"])
        prepared = json.loads(json.dumps(state))
        save(out / f"{case['name']}-graph-pre.json", ctl.graph(state["session_id"]))
        state = ctl.start(state["session_id"], state["revision"])
        target_id = state["pending_question"]["inquiry_target_id"]
        state = ctl.answer(
            state["session_id"],
            AnswerRequest(
                expected_revision=state["revision"],
                client_message_id=str(uuid4()),
                answer=case["answer"],
            ),
        )
        if state["status"] == "error":
            raise RuntimeError(state["error"])
        target = next(t for t in state["plan"]["targets"] if t["target_id"] == target_id)
        checks.append(
            {
                "case": case["name"],
                "expected_disposition": case["expected"],
                "actual_disposition": target["disposition"],
                "pass": target["disposition"] == case["expected"],
                "target_id": target_id,
            }
        )
        save(out / f"{case['name']}-graph-during.json", ctl.graph(state["session_id"]))
        if case["name"] == "industrial_positive":
            original = json.loads(json.dumps(state["venture"]["claims"]))
            state = ctl.answer(
                state["session_id"],
                AnswerRequest(
                    expected_revision=state["revision"],
                    client_message_id=str(uuid4()),
                    answer="Correction: the supposedly reused connector was rebuilt for each customer; the original reuse claim was wrong.",
                ),
            )
            if state["status"] == "error":
                raise RuntimeError(state["error"])
            reopened = next(t for t in state["plan"]["targets"] if t["target_id"] == target_id)
            checks.append(
                {
                    "case": "correction_reopens",
                    "pass": reopened["disposition"] == "active"
                    and all(c in state["venture"]["claims"] for c in original),
                    "original_claims_retained": len(original),
                    "target_id": target_id,
                }
            )
        state = ctl.finish(state["session_id"], state["revision"])
        saved_before_view = json.loads(json.dumps(state))
        graph = ctl.graph(state["session_id"])
        historical = ctl.graph(state["session_id"], prepared["revision"])
        save(out / f"{case['name']}-graph-post.json", graph)
        checks.append({
            "case": f"{case['name']}_graph_and_evaluations",
            "pass": (
                state["status"] == "finished"
                and prepared["evaluations"]["pre_interview"] == state["evaluations"]["pre_interview"]
                and bool(state["evaluations"]["post_interview"])
                and bool(state["evaluations"]["comparison"])
                and historical["as_of_revision"] == prepared["revision"]
                and len(ctl.get(state["session_id"])["model_calls"]) == len(saved_before_view["model_calls"])
                and ctl.get(state["session_id"])["revision"] == saved_before_view["revision"]
            ),
            "prepared_revision": prepared["revision"],
            "finished_revision": state["revision"],
            "graph_nodes": len(graph["nodes"]),
            "graph_edges": len(graph["edges"]),
        })
        save(
            out / f"{case['name']}.json",
            {"fixture": "synthetic development demonstration", "case": case, "session": state},
        )
        sessions[case["name"]] = state

    # A complete multi-turn generic profile on the same controller.
    case = CASES[0]
    state = ctl.create(
        CreateSession(
            profile_id="generic_accelerator_demo",
            application=case["application"],
            sector=case["sector"],
            stage=case["stage"],
            clock_mode="untimed",
        )
    )
    state = ctl.start(state["session_id"], state["revision"])
    for _ in range(7):
        if state["status"] != "active":
            break
        target = next(
            t
            for t in state["plan"]["targets"]
            if t["target_id"] == state["pending_question"]["inquiry_target_id"]
        )
        keys = [
            c["canonical_key"]
            for c in state["venture"]["conditions"]
            if c["condition_id"] in target["condition_ids"]
        ]
        text = next((FOLLOWUPS[k] for k in keys if k in FOLLOWUPS), case["answer"])
        state = ctl.answer(
            state["session_id"],
            AnswerRequest(
                expected_revision=state["revision"], client_message_id=str(uuid4()), answer=text
            ),
        )
    if state["status"] == "error":
        raise RuntimeError(state["error"])
    if state["status"] != "finished":
        state = ctl.finish(state["session_id"], state["revision"])
    save(
        out / "generic_complete.json",
        {"fixture": "synthetic development demonstration", "session": state},
    )

    canonical_before = digest(state["venture"])
    projection = project_criteria(state, config.profiles["yc_public_guidance"])
    save(
        out / "profile_reprojection.json",
        {
            "canonical_before_hash": canonical_before,
            "canonical_after_hash": digest(state["venture"]),
            "canonical_unchanged": canonical_before == digest(state["venture"]),
            "original_profile": "generic_accelerator_demo",
            "new_profile": "yc_public_guidance",
            "projection": projection,
        },
    )
    source_example = retrieval.search(
        "10 minute Zoom interview current users challenges demo",
        "program_guidance",
        profile_id="yc_public_guidance",
        allowed_source_ids=config.profiles["yc_public_guidance"]["allowed_source_ids"],
        top_k=3,
    )
    save(
        out / "retrieval_example.json",
        {
            "query": "10 minute Zoom interview current users challenges demo",
            "filters": {"scope": "program_guidance", "profile_id": "yc_public_guidance"},
            "backend": retrieval.info,
            "chunks": source_example,
        },
    )
    save(
        out / "run_summary.json",
        {
            "mode": "scripted_demo",
            "llm_calls_exercised": False,
            "decisions_experiment": "off",
            "ingestion": ingestion,
            "checks": checks,
            "all_passed": all(c["pass"] for c in checks),
            "generic_turns": state["turn_count"],
            "limitations": [
                "Development demonstrations use rules that know these mechanisms; not held-out generalization.",
                "Retrieval uses the backend identified in ingestion; local SQLite does not verify PostgreSQL/pgvector.",
                "Human assessment of live generated behavior remains required.",
            ],
        },
    )
    print(
        json.dumps(
            {
                "evidence_directory": str(out),
                "automatic_checks": len(checks),
                "passed": sum(c["pass"] for c in checks),
                "actual_original_chunks_retrieved": len(source_example),
                "generic_turns": state["turn_count"],
            },
            indent=2,
        )
    )
    if not all(c["pass"] for c in checks):
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "evidence/demo")
    run(parser.parse_args().out)
