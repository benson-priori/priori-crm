"""Period presets and chart buckets.

The income statement and the cashflow are tested in ``test_reports.py``.
"""

from datetime import date, timedelta
from itertools import pairwise

import pytest

from app.common.exceptions import BadRequestException
from app.common.report_periods import Granularity, build_buckets
from app.modules.statements.schemas import RangePreset, ResolvedPeriod

# Period resolution (pure, no DB)


@pytest.mark.no_db
class TestPeriodResolution:
    def test_custom_requires_both_dates(self):
        with pytest.raises(BadRequestException):
            ResolvedPeriod.resolve(RangePreset.CUSTOM, date(2026, 1, 1), None)
        with pytest.raises(BadRequestException):
            ResolvedPeriod.resolve(RangePreset.CUSTOM, None, date(2026, 1, 31))

    def test_custom_from_after_to_rejected(self):
        with pytest.raises(BadRequestException):
            ResolvedPeriod.resolve(
                RangePreset.CUSTOM, date(2026, 2, 1), date(2026, 1, 1)
            )

    def test_custom_range_too_long_rejected(self):
        with pytest.raises(BadRequestException):
            ResolvedPeriod.resolve(
                RangePreset.CUSTOM, date(2010, 1, 1), date(2026, 1, 1)
            )

    def test_dates_rejected_for_presets(self):
        with pytest.raises(BadRequestException):
            ResolvedPeriod.resolve(
                RangePreset.THIS_MONTH, date(2026, 1, 1), date(2026, 1, 31)
            )

    def test_last_month_across_year_boundary(self):
        period = ResolvedPeriod.resolve(RangePreset.LAST_MONTH, today=date(2026, 1, 15))
        assert period.date_from == date(2025, 12, 1)
        assert period.date_to == date(2025, 12, 31)

    def test_last_7_days_include_today(self):
        period = ResolvedPeriod.resolve(
            RangePreset.LAST_7_DAYS, today=date(2026, 6, 10)
        )
        assert (period.date_from, period.date_to) == (
            date(2026, 6, 4),
            date(2026, 6, 10),
        )

    def test_this_quarter_starts_on_quarter_month(self):
        period = ResolvedPeriod.resolve(
            RangePreset.THIS_QUARTER, today=date(2026, 5, 20)
        )
        assert period.date_from == date(2026, 4, 1)
        assert period.date_to == date(2026, 5, 20)

    def test_this_year_ends_today(self):
        period = ResolvedPeriod.resolve(RangePreset.THIS_YEAR, today=date(2026, 3, 1))
        assert period.date_from == date(2026, 1, 1)
        assert period.date_to == date(2026, 3, 1)


@pytest.mark.no_db
class TestBuckets:
    def test_buckets_cover_window_contiguously(self):
        for granularity in Granularity:
            buckets = build_buckets(date(2025, 1, 15), date(2025, 4, 2), granularity)
            assert buckets[0][0] == date(2025, 1, 15)
            assert buckets[-1][1] == date(2025, 4, 2)
            for start, end in buckets:
                assert start <= end
            for (_, prev_end), (next_start, _) in pairwise(buckets):
                assert next_start == prev_end + timedelta(days=1)

    def test_month_buckets_follow_calendar_months(self):
        buckets = build_buckets(date(2025, 1, 15), date(2025, 3, 10), Granularity.MONTH)
        assert buckets == [
            (date(2025, 1, 15), date(2025, 1, 31)),
            (date(2025, 2, 1), date(2025, 2, 28)),
            (date(2025, 3, 1), date(2025, 3, 10)),
        ]

    def test_december_month_bucket_handles_year_end(self):
        buckets = build_buckets(date(2025, 12, 1), date(2026, 1, 15), Granularity.MONTH)
        assert buckets == [
            (date(2025, 12, 1), date(2025, 12, 31)),
            (date(2026, 1, 1), date(2026, 1, 15)),
        ]
