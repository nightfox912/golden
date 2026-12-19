"""Before a scheduled procedure: what will the family pay, and what changes if they sign an out-of-network consent?

The cheapest place to save money is before the bill exists. At an in-network facility, an out-of-network
anesthesiologist or assistant surgeon can only charge the in-network share (California AB 72) unless the patient
signs a consent form in advance. This works out both numbers with the same rules the audit uses.

    python -m golden.estimate data/cases/c2_kevin      # the estimate Kevin could have had before his surgery
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

from golden.eoc import read_eoc
from golden.money import usd
from golden.rules import Accumulators, Encounter, Kind, Line, Plan, expected_shares


def estimate(plan: Plan, before: Accumulators, services: list[dict], facility_network: str = "in",
             emergency: bool = False, on: date | None = None) -> dict:
    """services: [{"id", "description", "kind", "billed", "allowed", "network", "provider"}], amounts in cents.
    `allowed` is the plan's expected allowed amount (from the plan's cost estimator or a past EOB)."""
    on = on or date.today()
    lines = [Line(s["id"], on, s["description"], Kind(s["kind"]), s["billed"], network=s.get("network", "in"),
                  provider=s.get("provider", "")) for s in services]
    allowed = {s["id"]: s["allowed"] for s in services}

    def run(consent: bool) -> tuple[int, list[dict]]:
        enc = Encounter(emergency=emergency, admitted=False, facility_network=facility_network, consent_to_out_of_network=consent)
        exp = expected_shares(lines, allowed, plan, enc, before)
        rows = [{"id": e.line_id, "description": e.description, "patient": e.patient, "may_collect": e.provider_may_collect,
                 "tier": e.tier, "why": e.tier_reason} for e in exp]
        return sum(r["may_collect"] or 0 for r in rows), rows

    total, rows = run(consent=False)
    oon = [l for l in lines if l.network == "out" and l.professional]
    result = {"total": total, "lines": rows, "warnings": []}
    if oon and facility_network == "in" and not emergency:
        signed_total, signed_rows = run(consent=True)
        result["if_consent_signed"] = {"total": signed_total, "lines": signed_rows}
        names = ", ".join(sorted({l.provider or l.description for l in oon}))
        result["warnings"].append(
            f"{names} {'is' if len(oon) == 1 else 'are'} out of network. Without a signed consent form you pay the in-network "
            f"share: about {usd(total)} in all. If you sign one, you could owe up to {usd(signed_total)}. You do not have to sign it; "
            f"you can ask for an in-network provider instead.")
    if facility_network == "out" and not emergency:
        result["warnings"].append("The facility itself is out of network: the surprise-bill protection does not apply. Ask for an "
                                  "in-network facility.")
    return result


def from_case(case_dir: Path) -> dict:
    """The estimate a case's family could have had before the procedure, from the allowed amounts on its EOB."""
    c = json.loads((case_dir / "case.json").read_text())
    plan = read_eoc((Path(__file__).resolve().parents[1] / "data" / "reference" / "eocs" / c["plan"]["eoc"]).read_text()).plan
    allowed = {x["line_id"]: x["allowed"] for x in c["eob"]["lines"]}
    services = [{"id": b["id"], "description": b["description"], "kind": b["kind"], "billed": b["billed"],
                 "allowed": allowed[b["id"]], "network": b["network"], "provider": b["provider"]} for b in c["bill"]]
    b = c["eob"]["before"]
    return estimate(plan, Accumulators(**b), services, c["facility"]["network"], c["encounter"]["emergency"],
                    date.fromisoformat(c["encounter"]["from"]))


if __name__ == "__main__":
    r = from_case(Path(sys.argv[1]))
    for l in r["lines"]:
        print(f"  {l['description'][:55]:55} {usd(l['may_collect']):>12}")
    print(f"  {'Total you would pay':55} {usd(r['total']):>12}")
    if "if_consent_signed" in r:
        print(f"  {'... if you sign the out-of-network consent':55} {usd(r['if_consent_signed']['total']):>12}")
    for w in r["warnings"]:
        print("\n" + w)
