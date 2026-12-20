"""NFR-02's two criteria, decided from the times and the probe's reads of `evaluation/verification/nfr02_handbook.py`."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "nfr02_handbook", Path(__file__).resolve().parents[2] / "verification" / "nfr02_handbook.py"
)
nfr02 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nfr02)


def reads(times_ms, *, start=100.0, ok=True):
    return [{"by": "api, page", "t": start + n, "ms": ms, "ok": ok} for n, ms in enumerate(times_ms)]


def test_searchable_within_ten_minutes_needs_the_version_current_in_time_and_every_question_given_its_passage():
    samples = reads([50] * 20)
    decided = nfr02.decide(accepted=100, held=None, approved=None, current=400, found_by=[True] * 3, samples=samples)
    assert decided["searchable_within"]["passed"] is True and decided["seconds_to_current"] == 300

    late = nfr02.decide(accepted=100, held=None, approved=None, current=701, found_by=[True] * 3, samples=samples)
    assert late["searchable_within"]["passed"] is False
    unfound = nfr02.decide(accepted=100, held=None, approved=None, current=400, found_by=[True, False, True],
                           samples=samples)
    assert unfound["searchable_within"]["passed"] is False
    never = nfr02.decide(accepted=100, held=150, approved=151, current=None, found_by=[], samples=samples)
    assert never["searchable_within"]["passed"] is False and never["seconds_to_current"] is None


def test_a_held_version_reports_the_time_to_held_and_the_time_without_the_wait_for_approval():
    decided = nfr02.decide(accepted=100, held=300, approved=330, current=380, found_by=[True], samples=reads([10]))

    assert decided["seconds_to_held"] == 200
    assert decided["seconds_to_approved"] == 230
    assert decided["seconds_to_current"] == 280
    assert decided["seconds_to_current_without_the_wait_for_approval"] == 250


def test_responsive_is_the_95th_percentile_by_nearest_rank_of_the_reads_during_indexing_and_none_failed():
    # Reads before the acceptance (t < 100) and after the version is current (t > 119) do not count.
    before, after = reads([5000], start=50), reads([5000], start=130)
    during = reads([100] * 19 + [3000])
    decided = nfr02.decide(accepted=100, held=None, approved=None, current=119, found_by=[True],
                           samples=before + during + after)
    figures = decided["responsive"]["during_indexing"]["all"]
    assert decided["responsive"]["passed"] is True
    assert (figures["samples"], figures["p95_ms"], figures["max_ms"], figures["over_bound"]) == (20, 100, 3000, 1)

    slow = nfr02.decide(accepted=100, held=None, approved=None, current=119, found_by=[True],
                        samples=reads([100] * 18 + [3000, 3000]))
    assert slow["responsive"]["passed"] is False
    failed = nfr02.decide(accepted=100, held=None, approved=None, current=119, found_by=[True],
                          samples=reads([100] * 19) + reads([100], start=110, ok=False))
    assert failed["responsive"]["passed"] is False
