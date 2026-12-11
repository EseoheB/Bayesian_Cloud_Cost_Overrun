"""
Knowledge Base -> Bayesian Network hand-off, end to end.

For every account the KB turns raw facts into evidence, then
bayes_module.assess.assess_account turns that evidence into p_overrun,
expected loss and a review flag.

Writes data/kb_assessments.json (input for Planning) and prints a summary.

Run:  python -m knowledge_base.run_pipeline            (400 synthetic accounts)
      python -m knowledge_base.run_pipeline --demo     (accounts A to F)
      python -m knowledge_base.run_pipeline --explain A001
"""
import argparse
import json
from pathlib import Path

from bayes_module.assess import assess_account
from knowledge_base.kb import CloudKnowledgeBase, EVIDENCE_NODES

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "data" / "kb_assessments.json"
DEMO_OUT_PATH = ROOT / "data" / "kb_demo_assessments.json"


def assess_all(kb):
    """KB evidence -> BN assessment for every account, highest loss first."""
    rows = []
    for a in kb.accounts():
        ev = kb.evidence(a)
        result = assess_account(ev, kb.monthly_bill(a), a)
        result["evidence"] = ev
        result["unknown_nodes"] = kb.unknown_nodes(a)
        result["fix_targets"] = kb.fix_targets(a)
        rows.append(result)
    rows.sort(key=lambda r: r["expected_loss"], reverse=True)
    return rows


def summarise(rows):
    n = len(rows)
    known = sum(len(r["evidence"]) for r in rows) / n
    flagged = [r for r in rows if r["flag"]]
    print(f"Accounts: {n}")
    print(f"Evidence nodes known per account: {known:.2f} of {len(EVIDENCE_NODES)}")
    for node in EVIDENCE_NODES:
        share = sum(node in r["evidence"] for r in rows) / n
        print(f"  {node:<26}{share:6.1%} known")
    print(f"Flagged for review: {len(flagged)} "
          f"({2 * len(flagged)} analyst hours to review all)")
    print(f"\n{'Account':<9}{'Bill':>11}{'P(overrun)':>12}{'Exp. loss':>11}  Flag")
    for r in rows[:10]:
        print(f"{r['account_id']:<9}{r['monthly_bill']:>11,.0f}"
              f"{r['p_overrun']:>12.4f}{r['expected_loss']:>11,.2f}  {r['flag']}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--demo", action="store_true", help="use accounts A to F")
    p.add_argument("--explain", metavar="ACCOUNT", help="print the KB's reasoning")
    args = p.parse_args()

    kb = CloudKnowledgeBase.demo() if args.demo else CloudKnowledgeBase.from_file()
    if args.explain:
        print(kb.explain(args.explain))
        print("\nFix targets:", kb.fix_targets(args.explain))
        print("Unchecked:  ", kb.unchecked(args.explain))
        return

    rows = assess_all(kb)
    out = DEMO_OUT_PATH if args.demo else OUT_PATH
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"source": "Knowledge Base evidence -> assess_account",
                   "accounts": rows}, f, indent=2)
    summarise(rows)
    print(f"\nSaved {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
