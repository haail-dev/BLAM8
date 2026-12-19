"""Fail closed on missing evidence, skipped tests or different releases."""
import json
import xml.etree.ElementTree as ET

from scripts.ci import release_matrices as checks


def test_matrix_contract():
    assert checks.case_ids(checks.BUSINESS) == {f"{n:02}" for n in range(1, 35)}
    assert checks.case_ids(checks.PLATFORM) == {p + n for p in "IKRDCPBAE" for n in "12345"}
    assert checks.PILOT <= checks.LAB <= checks.case_ids(checks.PLATFORM)
    assert len(json.loads((checks.FIXTURES / "expected.json").read_text())["replies"]) >= 12
    workflow = (checks.ROOT / ".github/workflows/offline-tests.yml").read_text()
    assert "--junitxml=.cache/full.xml && python scripts/ci/release_matrices.py ci .cache/full.xml" in workflow


def test_cannot_skip_or_drop_required_case():
    xml = ET.Element("testsuite")
    named = json.loads((checks.FIXTURES / "required.json").read_text())
    assert sum(map(len, named.values())) >= 41
    for suite in checks.MATRICES.values():
        for modules in suite.values():
            for module in modules.split():
                named.setdefault(checks.module_id(module), ["test_example"])
    for module, names in named.items():
        for name in names:
            ET.SubElement(xml, "testcase", classname=module, name=name)
    assert not checks.offline_errors(xml)
    row = next(c for c in xml if c.get("name") == "test_control[P3]")
    ET.SubElement(row, "skipped")
    assert checks.offline_errors(xml)
    xml.remove(row)
    assert checks.offline_errors(xml)


def test_release_requires_both_matrices_and_common_setup():
    config = json.loads((checks.FIXTURES / "expected.json").read_text())
    tree = "abc"
    record = dict(tree=tree, setup=config["fixtures"], profiles={})
    assert checks.acceptance_errors(record, tree)
    for name in config["replies"]:
        profile = record["profiles"][name] = {"setup": name}
        for key, matrix in checks.MATRICES.items():
            profile[key] = {case: dict(solo="Live", parallel="Match", solo_setup=name,
                                    parallel_setup=name, solo_tree=tree, parallel_tree=tree,
                                    evidence="controlled fixture")
                            for case in checks.case_ids(matrix)}
    assert not checks.acceptance_errors(record, tree)
    assert checks.acceptance_errors(record, "changed")
    for key, case in (("business", "17"), ("platform", "K4")):
        cell = record["profiles"]["Restaurant"][key][case]
        for field, value in (("solo", "Blocked"), ("parallel", "Drift"),
                             ("parallel_setup", "different"), ("evidence", ""),
                             ("solo_tree", "stale")):
            original = cell[field]
            cell[field] = value
            assert checks.acceptance_errors(record, tree)
            cell[field] = original
        if key == "platform":
            cell["solo"] = "Lab"
            assert checks.acceptance_errors(record, tree)
