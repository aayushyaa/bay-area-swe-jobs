"""Unit tests for daily state diffing, carry-forward resilience, and ATS parsing."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from backend.connectors.amazon import _parse_amazon_date, _parse_amazon_location_entry
from backend.connectors.apple import _parse_apple_iso, extract_apple_hydration_jobs
from backend.connectors.eightfold import _epoch_sec_to_iso
from backend.connectors.google import extract_google_jobs_from_html
from backend.connectors.workday import _location_from_external_path, _parse_posted_on
from backend.models import Job
from backend.state import merge_and_tag_jobs, update_history


def _make_job(
    job_id: str,
    company: str = "Stripe",
    title: str = "Software Engineer",
    posted_at: str | None = None,
    posted_at_precision: str = "none",
) -> Job:
    if posted_at and posted_at_precision == "none":
        posted_at_precision = "date" if posted_at.endswith("T00:00:00Z") else "datetime"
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
        posted_at_precision=posted_at_precision,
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

    def test_subsequent_run_preserves_first_seen_and_does_not_flag_old_posted_jobs(self) -> None:
        now = datetime(2026, 12, 8, 14, 0, tzinfo=timezone.utc)
        two_hours_ago = (now - timedelta(hours=2)).isoformat().replace("+00:00", "Z")
        six_months_ago = (now - timedelta(days=180)).isoformat().replace("+00:00", "Z")
        previous = {
            "old_posted_recent_bootstrap": {
                "id": "old_posted_recent_bootstrap",
                "company": "Stripe",
                "title": "Software Engineer",
                "level": "Software Engineer",
                "location": "San Francisco, CA",
                "url": "https://example.com/old",
                "posted_at": six_months_ago,
                "posted_at_precision": "datetime",
                "first_seen_at": two_hours_ago,
                "last_seen_at": two_hours_ago,
                "is_new_24h": False,
                "is_new_7d": False,
            },
            "old_undated": {
                "id": "old_undated",
                "company": "Stripe",
                "title": "Software Engineer II",
                "level": "Software Engineer",
                "location": "San Francisco, CA",
                "url": "https://example.com/undated",
                "posted_at": None,
                "first_seen_at": two_hours_ago,
                "last_seen_at": two_hours_ago,
                "is_new_24h": False,
                "is_new_7d": False,
            },
        }
        fresh = [
            _make_job("old_posted_recent_bootstrap", posted_at=six_months_ago),
            _make_job("old_undated", posted_at=None),
            _make_job("brand_new_undated", posted_at=None),
        ]
        merged, _ = merge_and_tag_jobs(fresh, failed_companies=set(), previous_by_id=previous, now=now)
        by_id = {j.id: j for j in merged}

        # Regression test: re-running 2h after bootstrap must NOT mark 6-month-old jobs as new_24h
        self.assertEqual(by_id["old_posted_recent_bootstrap"].first_seen_at, two_hours_ago)
        self.assertFalse(by_id["old_posted_recent_bootstrap"].is_new_24h)
        self.assertFalse(by_id["old_posted_recent_bootstrap"].is_new_7d)
        self.assertFalse(by_id["old_undated"].is_new_24h)
        # Genuinely newly discovered undated role on an already-tracked company IS flagged new
        self.assertTrue(by_id["brand_new_undated"].is_new_24h)

    def test_transient_failure_carries_forward_recent_jobs(self) -> None:
        now = datetime(2026, 12, 8, 14, 0, tzinfo=timezone.utc)
        yesterday = (now - timedelta(hours=24)).isoformat().replace("+00:00", "Z")
        stale = (now - timedelta(hours=96)).isoformat().replace("+00:00", "Z")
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

    def test_amazon_json_location_parser(self) -> None:
        raw = '{"normalizedStateName":"California","city":"Sunnyvale","type":"ONSITE","normalizedLocation":"Sunnyvale, California, USA"}'
        loc, wp = _parse_amazon_location_entry(raw)
        self.assertEqual(loc, "Sunnyvale, California, USA")
        self.assertEqual(wp, "On-site")

    def test_eightfold_epoch_precision(self) -> None:
        iso_date, prec_date = _epoch_sec_to_iso(1796774400)  # midnight UTC
        self.assertEqual(prec_date, "date")
        self.assertTrue(iso_date and iso_date.endswith("T00:00:00Z"))
        iso_dt, prec_dt = _epoch_sec_to_iso(1796778005)  # 01:00:05 UTC
        self.assertEqual(prec_dt, "datetime")
        self.assertTrue(iso_dt and iso_dt.endswith("T01:00:05Z"))

    def test_apple_iso_and_hydration_parser(self) -> None:
        self.assertEqual(
            _parse_apple_iso("2026-12-09T06:23:18.340419014Z"),
            "2026-12-09T06:23:18.340419Z",
        )
        payload = '{"loaderData":{"search":{"totalRecords":1,"searchResults":[{"positionId":"2001","postingTitle":"iOS Software Engineer"}]}}}'
        escaped = payload.replace('"', '\\"')
        html = f'<script>window.__staticRouterHydrationData = JSON.parse("{escaped}");</script>'
        items, total = extract_apple_hydration_jobs(html)
        self.assertEqual(total, 1)
        self.assertEqual(items[0]["positionId"], "2001")

    def test_google_callback_parser(self) -> None:
        pad = "https://www.google.com/about/careers " + ("x" * 2000)
        html = (
            "<script>AF_initDataCallback({key: 'ds:1', hash: '2', "
            f'data:[[["12345","Software Engineer, Cloud","{pad}"]],null,587,20], '
            "sideChannel:{}});</script>"
        )
        items, total = extract_google_jobs_from_html(html)
        self.assertEqual(total, 587)
        self.assertEqual(items[0][0], "12345")


if __name__ == "__main__":
    unittest.main()
