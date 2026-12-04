"""Regression coverage for confirmed merged-project integration defects."""
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from apps.rentals.issuance import start_rental
from apps.rentals.models import Inspection, Rental
from apps.rentals.services import record_pre_issue, replace_after_inspection
from . import services
from .test_lifecycle import ContractFixtures, DEMO_LESSOR


@override_settings(**DEMO_LESSOR)
class FinalIntegrationTests(ContractFixtures, TestCase):
    def test_paid_problem_without_stock_needs_attention_not_cancellation_reason(self):
        contract, _ = services.create_contract(**self.request)
        self.settle_initial(contract);self.grant_employee(self.actor)
        inspection, reservation, assignment = replace_after_inspection(
            **self.issue_args(contract), condition_ok=False, completeness_ok=True,
            problems=[{"problem_type":"damage","description":"Synthetic final audit damage"}],reason="damaged")
        contract.refresh_from_db();self.stock.refresh_from_db()
        self.assertTrue(Inspection.objects.filter(pk=inspection.pk,product_item=self.stock).exists())
        self.assertEqual(self.stock.status,"unavailable");self.assertEqual(contract.status,"paid")
        self.assertTrue(contract.requires_attention);self.assertEqual(contract.attention_reason,"paid_no_replacement")
        self.assertEqual(reservation.status,"active");self.assertIsNone(reservation.cancelled_at)
        self.assertIsNone(assignment.released_at);self.assertFalse(Rental.objects.filter(reservation=reservation).exists())

    def test_paid_explicit_decline_needs_no_cancellation_reason(self):
        contract, _ = services.create_contract(**self.request)
        self.settle_initial(contract);self.grant_employee(self.actor)
        replace_after_inspection(**self.issue_args(contract),condition_ok=False,completeness_ok=True,
            problems=[{"problem_type":"damage","description":"Synthetic damaged item"}],reason="damaged",decline_replacement=True)
        contract.refresh_from_db();self.assertEqual(contract.attention_reason,"paid_replacement_declined")
        self.assertEqual(contract.status,"paid")

    def test_customer_reservations_distinguish_linked_and_legacy_rows(self):
        contract,_=services.create_contract(**self.request)
        client=APIClient();client.force_login(self.customer)
        response=client.get('/api/reservations/');self.assertEqual(response.status_code,200)
        rows={row['id']:row for row in response.data}
        self.assertEqual(rows[str(contract.reservation_id)]['contract_id'],str(contract.pk))
        self.assertIsNone(rows[str(self.reservation.pk)]['contract_id'])
        client.force_login(self.other_customer);self.assertEqual(client.get('/api/reservations/').data,[])

    def test_customer_rentals_expose_contract_link_without_legacy_payment(self):
        contract,_=services.create_contract(**self.request)
        self.settle_initial(contract);self.grant_employee(self.actor)
        record_pre_issue(**self.issue_args(contract),condition_ok=True,completeness_ok=True)
        rental,_=start_rental(**self.issue_args(contract))
        client=APIClient();client.force_login(self.customer)
        for url in ('/api/rentals/',f'/api/rentals/{rental.pk}/'):
            response=client.get(url);self.assertEqual(response.status_code,200)
            data=response.data[0] if isinstance(response.data,list) else response.data
            self.assertEqual(data['contract_id'],str(contract.pk));self.assertEqual(data['payments'],[]);self.assertIsNone(data['debt'])
        client.force_login(self.other_customer);self.assertEqual(client.get(f'/api/rentals/{rental.pk}/').status_code,404)
