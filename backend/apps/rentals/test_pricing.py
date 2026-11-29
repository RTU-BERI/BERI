"""Проверки чистого расчёта: запускаются обычным unittest без Django и БД."""

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal, Inexact, ROUND_DOWN, Rounded, localcontext
import unittest
from zoneinfo import ZoneInfo

from apps.rentals.pricing import calculate_rental_cost


class RentalCostTests(unittest.TestCase):
    started_at = datetime(2026, 1, 1, tzinfo=UTC)

    def test_actual_duration_is_proportional_to_supplied_rate(self):
        for duration, expected in (
            (timedelta(hours=1), "125.50"),
            (timedelta(minutes=30), "62.75"),
            (timedelta(hours=1, minutes=30), "188.25"),
            (timedelta(days=1, hours=2), "3263.00"),
        ):
            with self.subTest(duration=duration):
                self.assertEqual(
                    calculate_rental_cost(
                        self.started_at, self.started_at + duration, Decimal("125.50")
                    ),
                    Decimal(expected),
                )
        # Большой диапазон проверяет точность без искусственного ограничения срока.
        self.assertEqual(
            calculate_rental_cost(
                datetime.min.replace(tzinfo=UTC),
                datetime.max.replace(tzinfo=UTC),
                Decimal("0.01"),
            ),
            Decimal("876494.16"),
        )

    def test_minimum_includes_zero_and_subsecond_duration(self):
        for duration in (timedelta(0), timedelta(microseconds=1), timedelta(minutes=30)):
            with self.subTest(duration=duration):
                self.assertEqual(
                    calculate_rental_cost(
                        self.started_at, self.started_at + duration, Decimal("1.00")
                    ),
                    Decimal("1.00"),
                )

    def test_microseconds_determine_half_up_rounding(self):
        for microseconds, expected in (
            (1_004_999, "1.00"), (1_005_000, "1.01"), (1_005_001, "1.01"),
            (2_345_000, "2.35"),
        ):
            with self.subTest(microseconds=microseconds):
                self.assertEqual(
                    calculate_rental_cost(
                        self.started_at,
                        self.started_at + timedelta(microseconds=microseconds),
                        Decimal("3600.00"),
                    ),
                    Decimal(expected),
                )

    def test_invalid_timestamps_and_reversed_bounds_are_rejected(self):
        naive = self.started_at.replace(tzinfo=None)
        for started, ended in (
            (None, self.started_at), (self.started_at, None),
            ("2026-01-01", self.started_at), (self.started_at, 1),
            (date(2026, 1, 1), self.started_at),
            (naive, naive), (naive, self.started_at), (self.started_at, naive),
            (self.started_at, self.started_at - timedelta(microseconds=1)),
            (self.started_at, self.started_at.replace(hour=1, tzinfo=timezone(timedelta(hours=3)))),
            (datetime.min.replace(tzinfo=timezone(timedelta(hours=1))), self.started_at),
            (self.started_at, datetime.max.replace(tzinfo=timezone(timedelta(hours=-1)))),
        ):
            with self.subTest(started=started, ended=ended):
                with self.assertRaises(ValueError):
                    calculate_rental_cost(started, ended, Decimal("100.00"))

    def test_timezones_use_absolute_instants(self):
        ended = datetime(2026, 1, 1, 4, tzinfo=timezone(timedelta(hours=3)))
        self.assertEqual(
            calculate_rental_cost(self.started_at, ended, Decimal("100.00")),
            Decimal("100.00"),
        )
        same_instant = self.started_at.astimezone(timezone(timedelta(hours=-5)))
        self.assertEqual(
            calculate_rental_cost(self.started_at, same_instant, Decimal("100.00")),
            Decimal("1.00"),
        )

    def test_dst_transitions_and_repeated_hour_use_elapsed_time(self):
        zone = ZoneInfo("America/New_York")
        for started, ended, expected in (
            (datetime(2026, 3, 8, 1, 30, tzinfo=zone),
             datetime(2026, 3, 8, 3, 30, tzinfo=zone), "100.00"),
            (datetime(2026, 11, 1, 0, 30, tzinfo=zone),
             datetime(2026, 11, 1, 2, 30, tzinfo=zone), "300.00"),
            (datetime(2026, 11, 1, 1, 30, tzinfo=zone, fold=0),
             datetime(2026, 11, 1, 1, 30, tzinfo=zone, fold=1), "100.00"),
        ):
            with self.subTest(started=started, ended=ended):
                self.assertEqual(
                    calculate_rental_cost(started, ended, Decimal("100.00")),
                    Decimal(expected),
                )
        with self.assertRaises(ValueError):
            calculate_rental_cost(ended, started, Decimal("100.00"))

    def test_invalid_rates_are_rejected_even_for_zero_duration(self):
        for rate in (
            None, True, 1, 1.0, "1.00", Decimal("0"), Decimal("-1.00"),
            Decimal("NaN"), Decimal("sNaN"), Decimal("Infinity"), Decimal("-Infinity"),
            Decimal("10000000000.00"), Decimal("0.001"), Decimal("1.001"),
            Decimal("0.00000000000000000000000001"),
        ):
            with self.subTest(rate=rate):
                with self.assertRaises(ValueError):
                    calculate_rental_cost(self.started_at, self.started_at, rate)

    def test_limit_is_checked_after_rounding(self):
        for microseconds in (990_000, 991_000, 994_999, 995_000):
            ended = self.started_at + timedelta(seconds=9_999_999_999, microseconds=microseconds)
            with self.subTest(microseconds=microseconds):
                if microseconds < 995_000:
                    self.assertEqual(
                        calculate_rental_cost(self.started_at, ended, Decimal("3600.00")),
                        Decimal("9999999999.99"),
                    )
                else:
                    with self.assertRaises(ValueError):
                        calculate_rental_cost(self.started_at, ended, Decimal("3600.00"))

    def test_valid_rates_return_decimal_with_two_places(self):
        for rate, expected in (
            ("125.5000", "125.50"), ("1E+2", "100.00"),
            ("0.01", "1.00"), ("9999999999.99", "9999999999.99"),
        ):
            with self.subTest(rate=rate):
                result = calculate_rental_cost(
                    self.started_at, self.started_at + timedelta(hours=1), Decimal(rate)
                )
                self.assertIsInstance(result, Decimal)
                self.assertEqual(result, Decimal(expected))
                self.assertEqual(result.as_tuple().exponent, -2)

    def test_decimal_context_does_not_affect_calculation_or_leak_changes(self):
        with localcontext() as context:
            context.prec = 2
            context.rounding = ROUND_DOWN
            context.Emax = 2
            context.Emin = -2
            context.traps[Inexact] = True
            context.traps[Rounded] = True
            before = context.copy()
            for duration, rate, expected in (
                (timedelta(microseconds=1_005_000), "3600.00", "1.01"),
                (timedelta(minutes=20), "10.00", "3.33"),
            ):
                with self.subTest(duration=duration):
                    self.assertEqual(
                        calculate_rental_cost(
                            self.started_at, self.started_at + duration, Decimal(rate)
                        ),
                        Decimal(expected),
                    )
            self.assertEqual(str(context), str(before))
