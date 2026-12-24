"""The DPDP text we quote must have the corrigendum applied and dates from the notification."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("b", Path(__file__).parent.parent / "scripts" / "build_dpdp_text.py")
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)


def test_corrigendum_applied():
    p = b.corrected_pages()
    assert "given in such order." in p[32] and "every body corporate" in p[34] and "of this Gazette" not in p[24]
    assert "(g) “mental health establishment”" in p[38]


def test_commencement_follows_the_notification():
    c = b.commencement()
    assert c["act"]["5"] == "2027-05" and c["act"]["6(9)"] == "2026-11" and c["act"]["36"] == "2027-05"
    assert c["act"]["18"] == "2025-11" and c["rules"]["4"] == "2026-11" and c["rules"]["3"] == "2027-05"
