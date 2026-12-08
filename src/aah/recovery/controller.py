"""Choose a directive backed by the triggering observations and its diagnostic path."""

from dataclasses import dataclass, replace

from aah.context.candidates import Candidate, public_path, quote
from aah.domain import ContractError, StrategyId


OBJECTIVES = {
    StrategyId.GENERIC_RETRY: "Reassess the observed failure and verify the revised change.",
    StrategyId.REVIEW_REGRESSION: "Inspect the implicated change, preserve earlier behavior and rerun the approved checks.",
    StrategyId.RELOCALIZE: "Reconsider the earlier location and inspect the related dependency before verifying a revision.",
    StrategyId.REFRESH_EVIDENCE: "Recheck the current snapshot and gather fresh evidence for the historical reference.",
}


@dataclass(frozen=True)
class Strategy:
    strategy_id: StrategyId
    evidence_ids: tuple[str, ...]
    check_ids: tuple[str, ...]
    support: Candidate | None = None
    fallback: str | None = None

    @property
    def targets(self):
        return self.support.scope if self.support else ()

    def receipt(self, detection):
        return {"strategy_id": self.strategy_id, "trigger_ids": tuple(s.kind for s in detection.signals),
                "objective": OBJECTIVES[self.strategy_id], "targets": self.targets,
                "evidence_ids": self.evidence_ids, "path_refs": self.support.path_refs if self.support else (),
                "next_checks": self.check_ids, "confidence_status": "inferred" if self.support else "unspecified",
                "reason": "graph_supported" if self.support else "common_retry",
                "completion_observation": "subsequent_target_action" if self.support else "subsequent_change"}


def relation_candidate(row):
    if not public_path(row["path"]):
        raise ContractError("non-public diagnosis target")
    return Candidate("relation_evidence", row["path"], quote({
        "candidate": row["qualified_name"] or row["path"], "relations": row["support_relations"],
        "interpretation": "investigation candidate", "path_ref": row["support_ref"]}),
        "graph_public", row["snapshot_id"], row["candidate_id"], (row["path"],),
        row["evidence_ids"], path_refs=(row["support_ref"],))


def _ambiguous(rows):
    """Policy v2: the best score is shared by candidates in different files."""
    best = [c for c in rows if c["score"] == rows[0]["score"]]
    return len({c["path"] for c in best}) > 1


def select(detection, diagnosis, approved, *, changed_paths=(), allowed_paths=None):
    """``allowed_paths`` (graph policy v2) are the task's public modifiable paths. When given, a
    directive may only target those paths, and a best-score tie across files yields the common
    retry. ``None`` keeps the frozen v1 rule."""
    anchors = {s.kind: set(s.anchors) for s in detection.signals}
    refs = tuple(sorted(set().union(*anchors.values())))
    default = Strategy(StrategyId.GENERIC_RETRY, refs, approved)
    if not anchors:
        raise ContractError("a recovery directive requires an observed trigger")
    if diagnosis is None:
        return default
    candidates = diagnosis.candidates
    regression = [c for c in candidates if "T3" in c["trigger_ids"]
                  and c["score_components"]["modified"]]
    historical = sorted((c for c in diagnosis.historical if c["localized"]),
                        key=lambda c: (-c["score"], c["path"], c["candidate_id"]))
    alternatives = [c for c in candidates if {"T1", "T2"}.intersection(c["trigger_ids"]) and c["alternative"]
                    and c["path"] not in changed_paths]
    localized = any(c["localized"] for c in candidates)
    pools = ((StrategyId.REVIEW_REGRESSION, regression),
             (StrategyId.REFRESH_EVIDENCE, historical if not localized else []),
             (StrategyId.RELOCALIZE, alternatives))
    if allowed_paths is not None:
        allowed = set(allowed_paths)
        outside = any(pool for _, pool in pools)
        pools = tuple((kind, [c for c in pool if c["path"] in allowed]) for kind, pool in pools)
        for kind, pool in pools:
            if pool:
                if _ambiguous(pool):
                    return replace(default, fallback="AMBIGUOUS_TARGET")
                break
        else:
            return replace(default, fallback="TARGET_OUTSIDE_ALLOWED_PATHS" if outside else None)
    for kind, pool in pools:
        if pool:
            row = pool[0]
            break
    else:
        return default
    support = relation_candidate(row)
    return Strategy(kind, tuple(sorted(set(refs) | set(support.evidence_ids))), approved, support)
