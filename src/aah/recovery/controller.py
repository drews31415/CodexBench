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
    # Graph rules symbol-v1: the files of a best-score tie that the directive targets together.
    tied_paths: tuple[str, ...] = ()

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


TIE_FILES = 3
SYMBOL_KINDS = {"FUNCTION", "CLASS"}


def symbol_index(graph_document, changes, snapshot_id):
    """Graph rules symbol-v1 input: symbol spans of the linked graph at ``snapshot_id`` and the
    changed line ranges per path. A change whose hunks do not describe ``snapshot_id`` marks its
    whole file as changed, so the rule never treats an unknown region as unchanged."""
    spans = {n["node_id"]: (n["attributes"]["path"], *n["attributes"]["span"]) for n in graph_document["nodes"]
             if n["kind"] in SYMBOL_KINDS and n["namespace"] == "repo" and n["snapshot_id"] == snapshot_id
             and n["attributes"].get("span")}
    hunks = {}
    for record in changes:
        payload = record.payload if hasattr(record, "payload") else record["payload"]
        path = payload["path"]
        rows = [h for h in payload.get("hunks") or () if h["path"] == path]
        if payload.get("after_snapshot_id") != snapshot_id or not rows or hunks.get(path, ()) is None:
            hunks[path] = None
            continue
        hunks[path] = (*hunks.get(path, ()),
                       *((h["new_start"], h["new_start"] + max(h["new_count"], 1) - 1) for h in rows))
    return {"spans": spans, "hunks": hunks}


def _changed(row, symbols):
    if row["path"] not in symbols["hunks"]:
        return False
    ranges, span = symbols["hunks"][row["path"]], symbols["spans"].get(row["candidate_id"])
    if ranges is None or row["kind"] not in SYMBOL_KINDS or span is None:
        return True
    return any(start <= span[2] and span[1] <= end for start, end in ranges)


def _tied(pool):
    best = [c for c in pool if c["score"] == pool[0]["score"]]
    first = {}
    for c in best:
        first.setdefault(c["path"], c)
    return tuple(first[p] for p in sorted(first))


def merged_candidate(rows):
    if len(rows) == 1:
        return relation_candidate(rows[0])
    for row in rows:
        if not public_path(row["path"]):
            raise ContractError("non-public diagnosis target")
    return Candidate("relation_evidence", rows[0]["path"], quote({
        "candidates": [r["qualified_name"] or r["path"] for r in rows],
        "relations": [r["support_relations"] for r in rows],
        "interpretation": "tied investigation candidates", "path_refs": [r["support_ref"] for r in rows]}),
        "graph_public", rows[0]["snapshot_id"], identity_of(rows), tuple(sorted(r["path"] for r in rows)),
        tuple(sorted({e for r in rows for e in r["evidence_ids"]})), path_refs=tuple(r["support_ref"] for r in rows))


def identity_of(rows):
    return "+".join(r["candidate_id"] for r in rows)


def _select_symbols(detection, diagnosis, approved, default, refs, allowed_paths, symbols):
    """Graph rules symbol-v1 (DL-043)."""
    candidates = diagnosis.candidates
    allowed = set(allowed_paths)
    regression = [c for c in candidates if "T3" in c["trigger_ids"] and c["score_components"]["modified"]]
    historical = sorted((c for c in diagnosis.historical if c["localized"]),
                        key=lambda c: (-c["score"], c["path"], c["candidate_id"]))
    alternatives = [c for c in candidates if not _changed(c, symbols) and (
        {"T1", "T2"}.intersection(c["trigger_ids"]) and c["alternative"]
        or "T4" in c["trigger_ids"] and c["localized"] and c["kind"] in SYMBOL_KINDS)]
    localized = any(c["localized"] for c in candidates)
    pools = ((StrategyId.REVIEW_REGRESSION, regression),
             (StrategyId.REFRESH_EVIDENCE, historical if not localized else []),
             (StrategyId.RELOCALIZE, alternatives))
    outside = any(pool for _, pool in pools)
    for kind, pool in pools:
        pool = [c for c in pool if c["path"] in allowed]
        if pool:
            rows = _tied(pool)
            if len(rows) > TIE_FILES:
                return replace(default, fallback="AMBIGUOUS_TARGET")
            support = merged_candidate(rows)
            return Strategy(kind, tuple(sorted(set(refs) | set(support.evidence_ids))), approved, support,
                            tied_paths=tuple(sorted(r["path"] for r in rows)) if len(rows) > 1 else ())
    return replace(default, fallback="TARGET_OUTSIDE_ALLOWED_PATHS" if outside else None)


def _ambiguous(rows):
    """Policy v2: the best score is shared by candidates in different files."""
    best = [c for c in rows if c["score"] == rows[0]["score"]]
    return len({c["path"] for c in best}) > 1


def select(detection, diagnosis, approved, *, changed_paths=(), allowed_paths=None, symbols=None):
    """``allowed_paths`` (graph policy v2) are the task's public modifiable paths. When given, a
    directive may only target those paths, and a best-score tie across files yields the common
    retry. ``None`` keeps the frozen v1 rule. ``symbols`` (graph rules symbol-v1, from
    :func:`symbol_index`) selects the DL-043 rules and requires ``allowed_paths``."""
    anchors = {s.kind: set(s.anchors) for s in detection.signals}
    refs = tuple(sorted(set().union(*anchors.values())))
    default = Strategy(StrategyId.GENERIC_RETRY, refs, approved)
    if not anchors:
        raise ContractError("a recovery directive requires an observed trigger")
    if diagnosis is None:
        return default
    if symbols is not None:
        if allowed_paths is None:
            raise ContractError("symbol rules require allowed paths")
        return _select_symbols(detection, diagnosis, approved, default, refs, allowed_paths, symbols)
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
