"""Check the two offline suites and, separately, dated release results for a candidate."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/matrices"

# Each group maps workbook IDs to required offline regression modules.
# Live outcomes are a separate release decision, never inferred from a unit test.
BUSINESS = {
    "01 02 03 04 05 06 07": "party_rules matrices.test_seating",
    "08 09": "inbound_depth",
    "10 11 12": "booking_automation personal_debrief crm",
    "13 14 15 16": "settings_website knowledge_context_capture knowledge_floor",
    "17": "matrices.test_portal_answer portal_intention_nudge",
    "18 19 20 21": "portal portal_self_service",
    "22 23 24 25": "matrices.test_seating booking_capacity_database matrices.test_race",
    "26 27 28 29 30 31 32": "matrices.test_fresh portal_self_service",
    "33": "matrices.test_enquiry scheduling_pipeline draft_hold",
    "34": "money_policy",
}
PLATFORM = {
    "I1 I2 I3 I4 I5": "push draft_claim threading matrices.test_enquiry",
    "K1 K2 K3 K4 K5": "matrices.test_parallel matrices.test_portal_answer knowledge_floor portal",
    "R1 R2 R3 R4 R5": "party_rules matrices.test_seating",
    "D1 D2 D3 D4 D5": "matrices.test_fresh portal_self_service calendar_sync",
    "C1 C2 C3 C4 C5": "concierge_work_search concierge_confirm_first concierge_message_privacy_database",
    "P1 P2 P3 P4 P5": "concierge_checks responsibilities responsibilities_database crm_sequences",
    "B1 B2 B3 B4 B5": "personal_debrief morning_debrief",
    "A1 A2 A3 A4 A5": "booking_automation full_auto_holds matrices.test_controls",
    "E1 E2 E3 E4 E5": "matrices.test_parallel matrices.test_race matrices.test_fresh",
}
LAB = set("I5 K1 K2 R1 R5 D1 C4 P2 P3 B1 B2 A2 A3 E1 E2 E3 E4".split())
LIVE_BUSINESS = set("12 13 17 18 19 20 21 22 26 27 33 34".split())
PILOT = set("K1 K2 D1 C4 P2 P3 B1 B2 A2 A3 E1".split())
MATRICES = {"business": BUSINESS, "platform": PLATFORM}


def case_ids(groups):
    return {case for group in groups for case in group.split()}


def module_id(module):
    return "tests." + (module if "." in module else "test_" + module)


def offline_errors(report):
    """Use the runner's XML, including skips and collection failures."""
    errors = []
    observed = Counter()
    scope = {module_id(m) for groups in MATRICES.values()
             for modules in groups.values() for m in modules.split()}
    for case in report.iter("testcase"):
        module = case.get("classname", "")
        if (case.find("failure") is not None or case.find("error") is not None
                or (module in scope and case.find("skipped") is not None)):
            errors.append(f"{module}.{case.get('name')} did not pass")
        else:
            observed[module] += 1
    for label, groups in MATRICES.items():
        for ids, modules in groups.items():
            for module in modules.split():
                if not observed[module_id(module)]:
                    errors.append(f"{label} {ids} missing {module}")
    # Preserve individual parameter combinations, even on a filtered test run.
    minimum = json.loads((FIXTURES / "required.json").read_text())
    ran = Counter((c.get("classname"), c.get("name")) for c in report.iter("testcase"))
    for module, names in minimum.items():
        for name in names:
            if ran[module, name] != 1:
                errors.append(f"Missing or repeated test {module}.{name}")
    return errors


def acceptance_errors(receipt, tree):
    """Require both results against the same reviewed inputs on the candidate tree."""
    fixture = json.loads((FIXTURES / "expected.json").read_text())
    errors = []
    if ("Restaurant" not in fixture["required"] or len(fixture["replies"]) < 12
            or set(fixture["required"]) - set(fixture["replies"])):
        errors.append("Incomplete acceptance register")
    if receipt.get("tree") != tree or receipt.get("setup") != fixture["fixtures"]:
        errors.append("Wrong release tree or profile set")
    for profile in fixture["replies"]:
        row = receipt.get("profiles", {}).get(profile, {})
        # New profiles start in the parallel pilot. Every accepted business
        # must be listed alongside the restaurant before its first sign-off.
        full = profile in fixture["required"]
        for name, groups in MATRICES.items():
            required = case_ids(groups) if full else (PILOT if name == "platform" else set())
            for code in sorted(required):
                cell = row.get(name, {}).get(code, {})
                label = f"{profile} {name} {code}"
                setup = cell.get("solo_setup")
                if not setup or setup != cell.get("parallel_setup") or setup != row.get("setup"):
                    errors.append(label + " setup mismatch")
                if not (cell.get("solo_tree") == tree == cell.get("parallel_tree")):
                    errors.append(label + " build mismatch")
                if not str(cell.get("evidence") or "").strip():
                    errors.append(label + " missing evidence")
                needs_live = code in LIVE_BUSINESS if name == "business" else code not in LAB
                allowed = {"Live"} if needs_live else {"Live", "Lab"}
                if cell.get("solo") not in allowed or cell.get("parallel") != "Match":
                    errors.append(label + " incomplete or failed")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["ci", "release"])
    parser.add_argument("report", type=Path)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    errors = offline_errors(ET.parse(args.report))
    if args.command == "release":
        if not args.receipt:
            parser.error("Release needs a private receipt for both matrices")
        if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT):
            raise SystemExit("Test a clean candidate before release")
        tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=ROOT, text=True).strip()
        errors.extend(acceptance_errors(json.loads(args.receipt.read_text()), tree))
    if errors:
        raise SystemExit(f"Release held. {len(errors)} checks need attention.\n" + "\n".join(errors[:20]))
    print("Business and platform matrices passed", args.command)


if __name__ == "__main__":
    main()
