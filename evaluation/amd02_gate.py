"""AMD-02 (DL-035) BQ04·06 inclusion gate for new evaluation tasks: no review exemption.

Pure functions over status records; no private suite, source or review text is read here.
The curator side supplies each variant's private judgment (as ``evaluation.amd01_curator``
records it); the development side supplies each variant's public result (as
``benchmarks.main_public.amd01_objective`` records it). Main v1/v2 inclusions are not re-judged.
"""

from collections.abc import Mapping

from aah.domain import ContractError


GATE_VERSION = "amd02-bq04-06-strict-v1"
MIN_ALTERNATIVES = 2
MAX_REVISIONS = 1
JUDGED = {"PASS", "FAIL"}


def bq04_06(public: Mapping[str, Mapping], private: Mapping[str, Mapping]) -> dict:
    """``public``: name -> {"kind", "public_pass"}; ``private``: name -> {"kind", "status"}.

    PASS needs at least ``MIN_ALTERNATIVES`` public-passing alternatives, every one of which passes
    the private checks. Any private FAIL is a FAIL, whatever a review says. A non-judgment status
    (timeout, infrastructure) leaves the gate INCOMPLETE rather than filling it in.
    """
    if set(public) != set(private):
        raise ContractError("public and private variant records name different variants")
    for name in public:
        if public[name]["kind"] != private[name]["kind"]:
            raise ContractError(f"variant {name} has different kinds on the two sides")
        if type(public[name]["public_pass"]) is not bool:
            raise ContractError(f"variant {name} has no public result")
    counted = sorted(n for n, v in public.items() if v["kind"] == "alternative" and v["public_pass"])
    statuses = {n: private[n]["status"] for n in counted}
    failed = sorted(n for n, s in statuses.items() if s == "FAIL")
    unjudged = sorted(n for n, s in statuses.items() if s not in JUDGED)
    if len(counted) < MIN_ALTERNATIVES:
        status, reason = "FAIL", "TOO_FEW_ALTERNATIVES"
    elif failed:
        status, reason = "FAIL", "ALTERNATIVE_FAILS_PRIVATE_CHECKS"
    elif unjudged:
        status, reason = "INCOMPLETE", "ALTERNATIVE_NOT_JUDGED"
    else:
        status, reason = "PASS", None
    return {"gate_version": GATE_VERSION, "status": status, "reason": reason,
            "alternatives_counted": counted, "public_pass_private_fail": failed, "not_judged": unjudged}


def next_step(gate: Mapping, revisions_used: int) -> str:
    """ADMIT_CANDIDATE (the other BQ still apply), REVISE (once, before freeze), RERUN or HOLD."""
    if type(revisions_used) is not int or not 0 <= revisions_used <= MAX_REVISIONS:
        raise ContractError("revision count outside the AMD-02 limit")
    if gate.get("gate_version") != GATE_VERSION:
        raise ContractError("gate record from another version")
    if gate["status"] == "PASS":
        return "ADMIT_CANDIDATE"
    if gate["status"] == "INCOMPLETE":
        return "RERUN"
    return "REVISE" if revisions_used < MAX_REVISIONS else "HOLD"
