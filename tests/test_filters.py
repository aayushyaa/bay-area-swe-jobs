"""Unit tests for backend role and Bay Area location filters."""

from __future__ import annotations

import unittest

from backend.filters import classify_role, match_bay_area, normalize_title


class RoleClassificationTests(unittest.TestCase):
    def test_matches_software_engineer_titles(self) -> None:
        swe_titles = [
            "Software Engineer",
            "Software Engineer, Backend",
            "Software Engineer II",
            "Software Engineer (L4) - Distributed Systems",
            "Full-Stack Engineer, Growth",
            "Frontend Software Engineer",
            "Backend Engineer",
            "iOS Engineer",
            "Android Software Engineer",
            "Software Development Engineer",
            "Machine Learning Software Engineer",
            "Site Reliability Engineer",
            "Infrastructure Engineer",
            "Software Engineer - New Grad",
            "Software Engineering MTS",
            "Software Engineering AMTS (College Grad)",
            "#Software Engineer",
        ]
        for title in swe_titles:
            with self.subTest(title=title):
                self.assertEqual(classify_role(title), "Software Engineer")

    def test_matches_senior_software_engineer_titles(self) -> None:
        senior_titles = [
            "Senior Software Engineer",
            "Sr. Software Engineer, Storage",
            "Sr Software Engineer - Payments",
            "Senior Backend Engineer",
            "Senior Frontend Engineer",
            "Senior Full Stack Engineer",
            "Software Engineer (L5), Core Platform",
            "Software Engineer IV",
            "Software Development Engineer (SDE III)",
            "Senior Infrastructure Engineer",
            "Senior iOS Engineer",
            "Senior Machine Learning Engineer",
            "Senior Site Reliability Engineer",
            "Software Engineering SMTS - Data",
            "Software Engineer 5, Ads Identity & Audiences",
        ]
        for title in senior_titles:
            with self.subTest(title=title):
                self.assertEqual(classify_role(title), "Senior Software Engineer")

    def test_excludes_higher_levels_managers_interns_and_non_swe(self) -> None:
        excluded_titles = [
            "Staff Software Engineer",
            "Senior Staff Software Engineer",
            "Principal Software Engineer",
            "Distinguished Software Engineer",
            "Software Engineering PMTS",
            "Software Engineering LMTS",
            "Lead C++ Software Engineer",
            "Software Engineer, Data Platform Foundations Lead",
            "NVIDIA 2027 Internships: Software Engineering",
            "Software Engineer - Solutions",
            "Software Engineering Coordinator",
            "Engineering Manager, Payments",
            "Senior Engineering Manager",
            "Director of Software Engineering",
            "VP of Engineering",
            "Software Engineer Intern (Summer 2026)",
            "Software Engineering Co-op",
            "Lead Software Engineer",
            "Tech Lead, Backend",
            "Solutions Engineer",
            "Senior Sales Engineer",
            "Customer Support Engineer",
            "Mechanical Engineer",
            "Senior Electrical Engineer",
            "Hardware Engineer",
            "QA Engineer",
            "Data Analyst",
            "Product Manager",
            "Research Scientist",
            "Account Executive",
            "Software Architect",
        ]
        for title in excluded_titles:
            with self.subTest(title=title):
                self.assertIsNone(classify_role(title))


class BayAreaLocationTests(unittest.TestCase):
    def test_matches_bay_area_cities_and_regions(self) -> None:
        cases = [
            ("San Francisco, CA", "San Francisco"),
            ("SF, CA", "San Francisco"),
            ("San Francisco Bay Area", "Bay Area"),
            ("South San Francisco, CA", "Peninsula"),
            ("Palo Alto, CA", "Peninsula"),
            ("Menlo Park, California", "Peninsula"),
            ("Redwood City, CA", "Peninsula"),
            ("Mountain View, CA", "South Bay"),
            ("Sunnyvale, CA, United States", "South Bay"),
            ("US, CA, Santa Clara", "South Bay"),
            ("San Jose, CA", "South Bay"),
            ("Cupertino, CA", "South Bay"),
            ("Oakland, CA", "East Bay"),
            ("Berkeley, CA", "East Bay"),
            ("Fremont, CA", "East Bay"),
            ("Dublin, CA", "East Bay"),
            ("Newark, CA", "East Bay"),
            ("Richmond, CA", "East Bay"),
            ("San Rafael, CA", "North Bay"),
            ("San Francisco, CA; New York, NY", "San Francisco"),
            ("New York, NY | Palo Alto, CA", "Peninsula"),
            ("Remote / San Francisco", "San Francisco"),
        ]
        for location, expected_region in cases:
            with self.subTest(location=location):
                res = match_bay_area(location)
                self.assertIsNotNone(res, f"Expected match for {location!r}")
                assert res is not None
                self.assertEqual(res[1], expected_region)

    def test_rejects_non_bay_area_and_ambiguous_collisions(self) -> None:
        non_bay = [
            "New York, NY",
            "Seattle, WA",
            "Austin, TX",
            "Los Angeles, CA",
            "San Diego, CA",
            "Irvine, CA",
            "Remote - US",
            "Dublin, Ireland",
            "Newark, NJ",
            "Richmond, VA",
            "Concord, MA",
            "San Jose, Costa Rica",
            "San Jose, Philippines",
            "Oakland, FL",
            "Santa Clara, Cuba",
            "London, United Kingdom",
            "Bengaluru, India",
            "Santa Fe, NM",
            "SFDC Remote",
            '{"city":"Sunnyvale","normalizedLocation":"Sunnyvale, California, USA"}',
        ]
        for location in non_bay:
            with self.subTest(location=location):
                self.assertIsNone(match_bay_area(location), f"Unexpected match for {location!r}")

    def test_normalize_title(self) -> None:
        self.assertEqual(normalize_title("#Software  Engineer  -  Core"), "Software Engineer - Core")

    def test_uses_extra_locations_list(self) -> None:
        res = match_bay_area("New York, NY", ["Austin, TX", "San Francisco, CA"])
        self.assertIsNotNone(res)
        assert res is not None
        self.assertEqual(res[1], "San Francisco")


if __name__ == "__main__":
    unittest.main()
