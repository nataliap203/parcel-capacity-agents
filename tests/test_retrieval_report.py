import importlib.util

from projekt_nlp.config import ROOT

# scripts/ is not a package, so load the script by path.
spec = importlib.util.spec_from_file_location("retrieval_report", ROOT / "scripts" / "retrieval_report.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


def test_all_cases_hit_and_fragments_fit_the_limit():
    rows = report.evaluate()
    assert len(rows) == 20
    assert [row.case_id for row in rows if not row.hit] == []
    assert max(row.tokens for row in rows) < report.TOKEN_LIMIT
