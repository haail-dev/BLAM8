# Mandatory release checks

Every pull request runs both offline matrices inside the existing full offline job. A verified identical merge can reuse that job. Missing groups, absent or repeated pinned tests, failures and skips in the matrix suites block CI. The checks run on synthetic records and disposable PostgreSQL. They never use a production inbox.

The restaurant has 34 applicable business checks and 45 platform checks. Other profiles start with the 11 parallel controls. Before signing off another business, add it to the required list, define its applicable business checks and pin its reviewed inputs and expected decisions. Never regenerate unrelated expectations to resolve a difference.

## Release procedure

Before tagging or deploying, work from a clean checkout of the exact tested tree. Run the two commands below with PostgreSQL, Chrome and production CSS available. Keep the evidence file outside the checkout or in the ignored cache.

```bash
python tests/run_offline.py tests -q --basetemp=.cache/pytest-full --junitxml=.cache/full.xml
python scripts/ci/release_matrices.py release .cache/full.xml --receipt .cache/acceptance.json
```

A nonzero result holds the release. Check the linked observations and the actual effects in each account before approving. The release command checks the submitted data. It cannot observe a delivery, verify a claim in an evidence file or prevent a manual deployment from the hosting dashboard.

## Private acceptance record

Use the tree from `git rev-parse HEAD^{tree}`, the fixture fingerprint from expected.json and one entry per profile. The structure below illustrates a single cell. A partial file fails. Group the two-digit business IDs and platform IDs under their respective keys. Keep live records, secrets, customer messages and verification codes out of Git.

```json
{
  "tree": "<git tree>",
  "setup": "<fixture fingerprint>",
  "profiles": {
    "Restaurant": {
      "setup": "<reviewed profile fingerprint>",
      "business": {},
      "platform": {
        "K4": {
          "solo": "Live",
          "parallel": "Match",
          "solo_tree": "<git tree>",
          "parallel_tree": "<git tree>",
          "solo_setup": "<reviewed profile fingerprint>",
          "parallel_setup": "<reviewed profile fingerprint>",
          "evidence": "<dated private evidence reference>"
        }
      }
    }
  }
}
```

Use Live for observed end-to-end outcomes and Lab for the explicitly allowed controlled tests. Match requires both the reviewed expectation and the standalone outcome. Use a controlled environment for concurrent delivery and booking tests. A matching result on a different build or setup fails. Keep open or blocked cases open until the actual outcome is verified.
