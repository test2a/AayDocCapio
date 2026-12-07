"""Auto-Fetch end-of-run summary: tribunal failures must be visible."""

import app as appmod


def test_summary_reports_tribunal_failures_even_when_no_client_failed():
    """Regression: a run where every tribunal refresh failed said "0 failed".

    ``failed`` counts client downloads only, so the ITAT/GSTAT/CESTAT failures
    were dropped from the one line a user reads after a scheduled run.
    """
    text = appmod._auto_fetch_summary({
        "synced": 1, "failed": 0, "flagged": 0, "skipped": 0,
        "itat_failed": 1, "gstat_failed": 1, "cestat_failed": 2,
        "itat_fetched": 0, "gstat_fetched": 1, "cestat_fetched": 0,
    })

    assert "4 tribunal fetch(es) failed" in text
    assert "1 synced" in text
    assert "0 failed" in text          # client downloads, unchanged
    assert "0 ITAT / 1 GSTAT / 0 CESTAT" in text


def test_summary_reads_cleanly_when_nothing_failed():
    text = appmod._auto_fetch_summary({
        "synced": 3, "failed": 0, "flagged": 0, "skipped": 0,
        "itat_fetched": 2, "gstat_fetched": 1, "cestat_fetched": 1,
    })

    assert "0 tribunal fetch(es) failed" in text
    assert "2 ITAT / 1 GSTAT / 1 CESTAT" in text


def test_summary_tolerates_missing_keys():
    text = appmod._auto_fetch_summary({})

    assert "0 synced" in text
    assert "0 tribunal fetch(es) failed" in text
