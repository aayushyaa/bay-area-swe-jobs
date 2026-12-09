"""Unit tests for daily state diffing, carry-forward resilience, and ATS parsing."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from backend.connectors.amazon import _parse_amazon_date
from backend.connectors.workday import _location_from_external_path, _parse_posted_on
from backend.models import Job
from backend.state import merge_and_tag_jobs, update_history


def _make_job(
    job_id: str,
    company: str = "Stripe",
    title: str = "Software Engineer",
    posted_at: str | None = None,
) -> Job:
    return Job(
        id=job_id,
        company=company,
        category="Fintech",
        ats="greenhouse",
        title=title,
        level="Software Engineer",
        location="San Francisco, CA",
        region="San Francisco",
        department="Engineering",
        workplace_type="",
        url=f"https://example.com/jobs/{job_id}",
        posted_at=posted_at,
        first_seen_at="",
        last_seen_at="",
    )


class StateDiffTests(unittest.TestCase):
    def test_bootstrap_uses_posted_at_for_new_24h(self) -> None:
        now = datetime(2026, 12, 8, 14, 0, tzinfo=timezone.utc)
        fresh = [
            _make_job("j1", posted_at=(now - timedelta(hours=4)).isoformat().replace("+00:00", "Z")),
            _make_job("j2", posted_at=(now - timedelta(days=10)).isoformat().replace("+00:00", "Z")),
            _make_job("j3", posted_at=None),
        ]
        merged, carried = merge_and_tag_jobs(fresh, failed_companies=set(), previous_by_id={}, now=now)
        by_id = {j.id: j for j in merged}
        self.assertEqual(carried, 0)
        self.assertTrue(by_id["j1"].is_new_24h)
        self.assertFalse(by_id["j2"].is_new_24h)
        self.assertFalse(by_id["j3"].is_new_24h)

    def test_subsequent_run_preserves_first_seen_and_tags_newly_discovered(self) -> None:
        now = datetime(2026, 12, 8, 14, 0, tzinfo=timezone.utc)
        old_seen = (now - timedelta(days=5)).isoformat().replace("+00:00", "Z")
        previous = {
            "existing": {
                "id": "existing",
                "company": "Stripe",
                "title": "Software Engineer",
                "level": "Software Engineer",
                "location": "San Francisco, CA",
                "url": "https://example.com/existing",
                "first_seen_at": old_seen,
                "last_seen_at": (now - timedelta(days=1)).isoformat().replace("+00:00", "Z"),
            }
        }
        fresh = [
            _make_job("existing", posted_at=None),
            _make_job("brand_new", posted_at=None),
        ]
        merged, _ = merge_and_tag_jobs(fresh, failed_companies=set(), previous_by_id=previous, now=now)
        by_id = {j.id: j for j in merged}

        self.assertEqual(by_id["existing"].first_seen_at, old_seen)
        self.assertFalse(by_id["existing"].is_new_24h)
        self.assertTrue(by_id["existing"].is_new_7d)
        self.assertTrue(by_id["brand_new"].is_new_24h)

    def test_transient_failure_carries_forward_recent_jobs(self) -> None:
        now = datetime(2026, 12, 8, 14, 0, tzinfo=timezone.utc)
        yesterday = (now - timedelta(hours=24)).isoformat().replace("+00:00", "Z")
        stale = (now - timedelta(hours=72)).isoformat().replace("+00:00", "Z")
        previous = {
            "recent_fail": {
                "id": "recent_fail",
                "company": "NVIDIA",
                "title": "Senior Software Engineer",
                "level": "Senior Software Engineer",
                "location": "Santa Clara, CA",
                "url": "https://example.com/nv1",
                "first_seen_at": yesterday,
                "last_seen_at": yesterday,
            },
            "stale_fail": {
                "id": "stale_fail",
                "company": "NVIDIA",
                "title": "Software Engineer",
                "level": "Software Engineer",
                "location": "Santa Clara, CA",
                "url": "https://example.com/nv2",
                "first_seen_at": stale,
                "last_seen_at": stale,
            },
        }
        merged, carried = merge_and_tag_jobs(
            fresh_jobs=[],
            failed_companies={"NVIDIA"},
            previous_by_id=previous,
            now=now,
        )
        self.assertEqual(carried, 1)
        self.assertEqual([j.id for j in merged], ["recent_fail"])

    def test_update_history_deduplicates_same_day(self) -> None:
        now = datetime(2026, 12, 8, 14, 0, tzinfo=timezone.utc)
        hist = [{"date": "2026-12-08", "total_jobs": 100}]
        updated = update_history(
            hist,
            now=now,
            total_jobs=250,
            new_24h_count=12,
            swe_count=150,
            senior_swe_count=100,
            companies_hiring=50,
            sources_ok=150,
            sources_total=160,
        )
        self.assertEqual(len(updated), 1)
        self.assertEqual(updated[0]["total_jobs"], 250)


class ConnectorParserTests(unittest.TestCase):
    def test_workday_posted_on_parser(self) -> None:
        now = datetime(2026, 12, 8, 14, 30, tzinfo=timezone.utc)
        self.assertEqual(_parse_posted_on("Posted Today", now), "2026-12-08T00:00:00Z")
        self.assertEqual(_parse_posted_on("Posted Yesterday", now), "2026-12-07T00:00:00Z")
        self.assertEqual(_parse_posted_on("Posted 4 Days Ago", now), "2026-12-04T00:00:00Z")
        self.assertIsNone(_parse_posted_on("Posted 30+ Days Ago", now))

    def test_workday_location_from_external_path(self) -> None:
        self.assertEqual(
            _location_from_external_path("/job/US-CA-Santa-Clara/Senior-Software-Engineer_JR1234"),
            "US CA Santa Clara",
        )

    def test_amazon_date_parser(self) -> None:
        self.assertEqual(_parse_amazon_date("December  4, 2026"), "2026-12-04T00:00:00Z")
        self.assertIsNone(_parse_amazon_date(""))


if __name__ == "__main__":
    unittest.main()
