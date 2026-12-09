"""Unit tests for compensation extraction (base salary, equity, bonus) and fiscal calendar metadata."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from backend.compensation import (
    extract_ashby_compensation,
    extract_compensation_from_text,
    extract_lever_compensation,
)


class CompensationExtractionTests(unittest.TestCase):
    def test_extracts_bay_area_zone_from_greenhouse_html(self) -> None:
        html_body = (
            "&lt;p&gt;Our company processes $20M-$50M in payment volume.&lt;/p&gt;"
            "&lt;p&gt;Zone 2 (Austin, Denver) base salary range: $165,000 - $210,000 USD.&lt;/p&gt;"
            "&lt;p&gt;Zone 1 (San Francisco Bay Area, CA) base salary range: $205,000 - $275,000 USD "
            "plus equity (RSUs) and annual bonus.&lt;/p&gt;"
        )
        info = extract_compensation_from_text(html_body)
        self.assertEqual(info.salary_min, 205_000)
        self.assertEqual(info.salary_max, 275_000)
        self.assertIsNone(info.equity_min)
        self.assertTrue(info.has_equity)
        self.assertTrue(info.has_bonus)
        self.assertEqual(info.comp_source, "posting_text")

    def test_extracts_google_commaless_salary_bonus_equity(self) -> None:
        text = "US: $147000 - $210000 (USD) + 15% bonus target + equity + benefits"
        info = extract_compensation_from_text(text)
        self.assertEqual(info.salary_min, 147_000)
        self.assertEqual(info.salary_max, 210_000)
        self.assertTrue(info.has_equity)
        self.assertTrue(info.has_bonus)
        self.assertEqual(info.comp_source, "posting_text")

    def test_does_not_assign_base_salary_to_equity_when_equity_precedes_base(self) -> None:
        text = "Total rewards includes bonus, equity, and base salary $187,200 - $234,000 USD."
        info = extract_compensation_from_text(text)
        self.assertEqual(info.salary_min, 187_200)
        self.assertEqual(info.salary_max, 234_000)
        self.assertIsNone(info.equity_min)
        self.assertTrue(info.has_equity)

    def test_ignores_company_revenue_and_funding_ranges(self) -> None:
        text = "We raised $150,000 - $250,000 in seed funding and offer a $5,000 relocation stipend."
        info = extract_compensation_from_text(text)
        self.assertIsNone(info.salary_min)
        self.assertIsNone(info.salary_max)
        self.assertEqual(info.comp_source, "none")

    def test_extracts_single_salary_value(self) -> None:
        text = "The base salary for this California early-career role is $153,000 per year plus company stock."
        info = extract_compensation_from_text(text)
        self.assertEqual(info.salary_min, 153_000)
        self.assertEqual(info.salary_max, 153_000)
        self.assertTrue(info.has_equity)

    def test_ashby_structured_salary_and_equity(self) -> None:
        comp_obj = {
            "compensationTierSummary": "$207K – $285K • Offers Equity",
            "summaryComponents": [
                {
                    "compensationType": "Salary",
                    "interval": "1 YEAR",
                    "currencyCode": "USD",
                    "minValue": 207000,
                    "maxValue": 285000,
                },
                {
                    "compensationType": "EquityCashValue",
                    "interval": "1 YEAR",
                    "currencyCode": "USD",
                    "minValue": 100000,
                    "maxValue": 180000,
                },
            ],
        }
        info = extract_ashby_compensation(comp_obj)
        self.assertEqual(info.salary_min, 207_000)
        self.assertEqual(info.salary_max, 285_000)
        self.assertEqual(info.equity_min, 100_000)
        self.assertEqual(info.equity_max, 180_000)
        self.assertTrue(info.has_equity)
        self.assertEqual(info.comp_source, "ats_structured")

    def test_ashby_falls_back_to_description_when_comp_null(self) -> None:
        desc = "San Francisco, CA base salary range: $272,000 - $304,000 plus equity package."
        info = extract_ashby_compensation(None, description_plain=desc)
        self.assertEqual(info.salary_min, 272_000)
        self.assertEqual(info.salary_max, 304_000)
        self.assertTrue(info.has_equity)
        self.assertEqual(info.comp_source, "posting_text")

    def test_lever_structured_salary_and_equity_text(self) -> None:
        sal_range = {"currency": "USD", "interval": "per-year-salary", "min": 196000, "max": 242000}
        info = extract_lever_compensation(sal_range, salary_desc="Includes equity grants and annual bonus.")
        self.assertEqual(info.salary_min, 196_000)
        self.assertEqual(info.salary_max, 242_000)
        self.assertTrue(info.has_equity)
        self.assertTrue(info.has_bonus)
        self.assertEqual(info.comp_source, "ats_structured")


class FiscalCalendarConfigTests(unittest.TestCase):
    def test_companies_json_fiscal_months_valid(self) -> None:
        cfg_path = Path(__file__).resolve().parent.parent / "config" / "companies.json"
        companies = json.loads(cfg_path.read_text(encoding="utf-8"))["companies"]
        by_name = {c["name"]: c for c in companies}
        self.assertEqual(by_name["Apple"].get("fiscal_year_start_month"), 10)
        self.assertEqual(by_name["NVIDIA"].get("fiscal_year_start_month"), 2)
        self.assertEqual(by_name["Microsoft"].get("fiscal_year_start_month"), 7)
        self.assertIn("Google", by_name)
        self.assertIn("Meta", by_name)
        self.assertEqual(by_name["Qualcomm"].get("fiscal_year_start_month"), 10)
        self.assertEqual(by_name["Broadcom"].get("fiscal_year_start_month"), 11)
        for c in companies:
            m = c.get("fiscal_year_start_month", 1)
            self.assertTrue(1 <= m <= 12, f"Invalid fiscal_year_start_month for {c['name']}: {m}")


if __name__ == "__main__":
    unittest.main()
