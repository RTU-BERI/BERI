"""Rental returns through the API and real PostgreSQL transactions."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from apps.inventory.models import ProductItem
from apps.payments.models import Payment
from apps.reservations.services import ReservationConflict, create_reservation
from .models import Inspection, InspectionProblem, Rental
from .returns import complete_return
from .test_rental_start import RentalStartFixtures


class ReturnFixtures(RentalStartFixtures):
    def setUp(self):
        super().setUp()
        self.rental, _ = self.start()
        self.grant_return_permissions(self.actor)
        self.healthy_return = {"condition_ok": True, "completeness_ok": True}

    def grant_return_permissions(self, actor):
        for app, code in (
            ("rentals", "change_rental"),
            ("rentals", "add_inspection"),
            ("rentals", "add_inspectionproblem"),
            ("inventory", "change_productitem"),
        ):
            actor.user_permissions.add(Permission.objects.get(
                content_type__app_label=app, codename=code
            ))

    def finish(self, **overrides):
        payload = {
            **self.healthy_return,
            "actor_account_id": self.actor.pk,
            "rental_id": self.rental.pk,
        }
        payload.update(overrides)
        return complete_return(**payload)


class ReturnServiceTests(ReturnFixtures, TestCase):
    def test_healthy_return_uses_issued_rate_and_a_single_timestamp(self):
        ended_at = self.rental.started_at + timedelta(minutes=37, seconds=30)
        self.write(self.tariff, hourly_rate=Decimal("999.00"))
        original_inspection = Inspection.objects.values().get(pk=self.inspection.pk)
        with patch("apps.rentals.returns.timezone.now", return_value=ended_at):
            rental, inspection, created = self.finish()

        self.assertTrue(created)
        self.rental.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(rental.pk, self.rental.pk)
        self.assertEqual(self.rental.status, Rental.Status.COMPLETED)
        self.assertEqual(self.rental.ended_by_employee_id, self.employee.pk)
        self.assertEqual(self.rental.ended_at, ended_at)
        self.assertEqual(self.rental.final_amount, Decimal("78.44"))
        self.assertEqual(self.item.status, ProductItem.Status.AVAILABLE)
        self.assertEqual(self.item.status_changed_at, ended_at)
        self.assertEqual(inspection.inspected_at, ended_at)
        self.assertEqual(inspection.inspection_type, Inspection.Type.RETURN)
        self.assertEqual(inspection.rental_id, self.rental.pk)
        self.assertIsNone(inspection.reservation_id)
        self.assertEqual(Inspection.objects.values().get(pk=self.inspection.pk), original_inspection)
        self.assertFalse(Payment.objects.filter(rental=rental).exists())

    def test_damage_and_missing_components_quarantine_item_and_replay_exactly(self):
        observations = {
            "condition_ok": False,
            "completeness_ok": False,
            "comment": "Осмотр при возврате",
            "problems": [
                {"problem_type": "damage", "description": "Трещина"},
                {"problem_type": "missing_component", "description": "Нет кабеля",
                 "product_component_id": self.component.pk, "missing_quantity": 2},
            ],
        }
        rental, inspection, created = self.finish(**observations)
        self.assertTrue(created)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, ProductItem.Status.UNAVAILABLE)
        self.assertEqual(list(inspection.problems.order_by("pk").values_list(
            "problem_type", "product_component_id", "missing_quantity"
        )), [("damage", None, None), ("missing_component", self.component.pk, 2)])

        # Later catalogue edits cannot change or invalidate the historical result.
        self.write(self.component, quantity=1)
        before = self.snapshot()
        repeated, same_inspection, created = self.finish(**observations)
        self.assertFalse(created)
        self.assertEqual(same_inspection.pk, inspection.pk)
        self.assertEqual(repeated.final_amount, rental.final_amount)
        self.assertEqual(self.snapshot(), before)
        self.reject(lambda: self.finish(**{**observations, "comment": "Изменено"}))

    def test_return_replay_does_not_release_a_later_booking(self):
        _, inspection, _ = self.finish()
        create_reservation(
            customer_account_id=self.other_customer.pk,
            product_id=self.product.pk,
            pickup_point_id=self.point.pk,
            request_id=uuid4(),
        )
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, ProductItem.Status.RESERVED)
        _, repeated, created = self.finish()
        self.assertFalse(created)
        self.assertEqual(repeated.pk, inspection.pk)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, ProductItem.Status.RESERVED)

    def test_rejects_inconsistent_item_state_and_foreign_employee(self):
        other_actor = self.another_actor()
        self.grant_return_permissions(other_actor)
        other_profile = other_actor.employee
        other_profile.pickup_point = self.other_point
        other_profile.save()
        self.reject(lambda: self.finish(actor_account_id=other_actor.pk), PermissionDenied)
        self.write(self.item, status=ProductItem.Status.AVAILABLE)
        self.reject(self.finish)

    def test_pricing_failure_leaves_rental_and_inspection_unchanged(self):
        self.write(self.rental, hourly_rate_applied=Decimal("9999999999.99"))
        ended_at = self.rental.started_at + timedelta(hours=2)
        with patch("apps.rentals.returns.timezone.now", return_value=ended_at):
            self.reject(self.finish)

    def test_late_write_failure_rolls_back_inspection_problems_and_rental(self):
        with patch("apps.rentals.returns._set_item_status", side_effect=RuntimeError):
            self.reject(
                lambda: self.finish(
                    condition_ok=False,
                    problems=[{"problem_type": "damage", "description": "Трещина"}],
                ),
                RuntimeError,
            )


class ReturnApiTests(ReturnFixtures, TestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse("rental-return", kwargs={"pk": self.rental.pk})
        self.client = APIClient()
        self.client.force_authenticate(self.actor)

    def test_post_and_exact_retry_return_the_same_public_result(self):
        first = self.client.post(self.url, self.healthy_return, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        second = self.client.post(self.url, self.healthy_return, format="json")
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(first.data, second.data)
        self.assertEqual(first.data["item_status"], "available")
        self.assertEqual(first.data["status"], "completed")
        self.assertEqual(first.data["inspection"]["inspected_at"], first.data["ended_at"])
        self.assertNotIn(self.method.external_id, str(first.data))
        self.assertEqual(Inspection.objects.filter(rental=self.rental).count(), 1)

    def test_scoped_endpoint_checks_role_permissions_and_employee_pickup_point(self):
        def post(url=self.url):
            return self.client.post(url, self.healthy_return, format="json")

        before = self.snapshot()
        for user in (None, self.customer, self.make_customer(account_type="employee")):
            self.client.force_authenticate(user)
            self.assertEqual(post().status_code, 403)
        self.client.force_authenticate(self.actor)
        self.assertEqual(post(reverse("rental-return", kwargs={"pk": uuid4()})).status_code, 404)
        self.employee.pickup_point = self.other_point
        self.employee.save()
        self.assertEqual(post().status_code, 404)
        self.employee.pickup_point = self.point
        self.employee.save()
        for permission in self.actor.user_permissions.filter(
            codename__in=("change_rental", "add_inspection", "change_productitem")
        ):
            self.actor.user_permissions.remove(permission)
            self.assertEqual(post().status_code, 403)
            self.actor.user_permissions.add(permission)
        self.assertEqual(self.snapshot(), before)

    def test_problem_permission_required_for_negative_inspection(self):
        permission = self.actor.user_permissions.get(codename="add_inspectionproblem")
        self.actor.user_permissions.remove(permission)
        before = self.snapshot()
        response = self.client.post(self.url, {
            **self.healthy_return, "condition_ok": False,
            "problems": [{"problem_type": "damage", "description": "Трещина"}],
        }, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_input_does_not_write(self):
        before = self.snapshot()
        for payload in (
            {},
            {**self.healthy_return, "employee_id": self.employee.pk},
            {**self.healthy_return, "final_amount": "1.00"},
            {**self.healthy_return, "condition_ok": "true"},
            {**self.healthy_return, "condition_ok": False},
            {**self.healthy_return, "comment": "invalid\u0000text"},
            {**self.healthy_return, "completeness_ok": False, "problems": [
                {"problem_type": "missing_component", "description": "Нет кабеля",
                 "product_component_id": self.component.pk, "missing_quantity": 3},
            ]},
        ):
            with self.subTest(payload=payload):
                response = self.client.post(self.url, payload, format="json")
                self.assertEqual(response.status_code, 400, response.data)
                self.assertEqual(self.snapshot(), before)

    def test_session_post_requires_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.actor)
        self.assertEqual(client.post(self.url, self.healthy_return, format="json").status_code, 403)
        client.get("/api/auth/csrf/")
        response = client.post(self.url, self.healthy_return, format="json",
                               HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(response.status_code, 201, response.data)


class ReturnConcurrencyTests(ReturnFixtures, TransactionTestCase):
    def race(self, first, second):
        self.assertEqual(connection.vendor, "postgresql")
        barrier = Barrier(2)

        def worker(args):
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
                    cursor.execute("SET statement_timeout = '10s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pid = cursor.fetchone()[0]
                barrier.wait(timeout=10)
                try:
                    rental, inspection, created = self.finish(**args)
                    return pid, (created, inspection.pk, rental.final_amount)
                except ReservationConflict as error:
                    # A database timeout or deadlock is never an acceptable losing result.
                    if error.__cause__ is not None:
                        raise
                    return pid, "conflict"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker, args) for args in (first, second)]
            results = [future.result(timeout=20) for future in futures]
        self.assertNotEqual(results[0][0], results[1][0])
        return [result for _, result in results]

    def test_identical_concurrent_returns_commit_once_and_return_same_amount(self):
        results = self.race({}, {})
        self.assertCountEqual([result[0] for result in results], [True, False])
        self.assertEqual(results[0][1:], results[1][1:])
        self.assertEqual(Inspection.objects.filter(rental=self.rental).count(), 1)
        self.rental.refresh_from_db()
        self.assertEqual(self.rental.final_amount, results[0][2])

    def test_conflicting_concurrent_returns_keep_only_the_winners_history(self):
        other_actor = self.another_actor()
        self.grant_return_permissions(other_actor)
        results = self.race({}, {
            "actor_account_id": other_actor.pk,
            "condition_ok": False,
            "problems": [{"problem_type": "damage", "description": "Трещина"}],
        })
        self.assertEqual(results.count("conflict"), 1)
        inspection = Inspection.objects.get(rental=self.rental)
        self.rental.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(inspection.employee_id, self.rental.ended_by_employee_id)
        if results[0] == "conflict":
            self.assertEqual(self.item.status, ProductItem.Status.UNAVAILABLE)
            self.assertEqual(InspectionProblem.objects.get(inspection=inspection).description, "Трещина")
        else:
            self.assertEqual(self.item.status, ProductItem.Status.AVAILABLE)
            self.assertFalse(inspection.problems.exists())
