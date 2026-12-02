"""Synthetic factories ONLY for disposable Django test databases.

Deliberate base Model.save manufactures SQL facts; it is not a payment/provider
or a supported runtime write API. Never import this module from application code.
"""
from datetime import timedelta
from decimal import Decimal
import uuid
from django.db import connection, models
from django.utils import timezone
from apps.rentals.test_support import FixtureMixin as LegacyFixtures
from apps.integrations.models import Organization, ExchangeRate
from apps.contract_payments.models import RentalExtension, ContractPayment
from apps.documents.models import RentalDocument
from apps.telegram_integration.models import TelegramBinding, TelegramLinkToken, RentalNotification, TelegramAction
from apps.contracts.models import RentalContract

ACADEMIC_TABLES = {
    "organization", "exchange_rate", "rental_contract", "rental_contract_transition", "rental_extension",
    "contract_payment", "rental_document", "telegram_binding", "telegram_link_token",
    "rental_notification", "telegram_action",
}


def insert_fact(model, **values):
    if connection.vendor != "postgresql" or not connection.settings_dict["NAME"].startswith("test_"):
        raise RuntimeError("Synthetic factories require a disposable test PostgreSQL database.")
    obj = model(**values)
    models.Model.save(obj, force_insert=True)
    return obj


class AcademicFixtures(LegacyFixtures):
    def setUp(self):
        super().setUp()
        self.now = timezone.now()
        self.contract = self.make_contract()

    def make_contract(self, *, status="awaiting_payment", **overrides):
        pk = uuid.uuid4()
        now = timezone.now()
        values = dict(id=pk, number="AC-"+pk.hex.upper(), customer=self.customer,
            reservation=self.reservation, rental=None, tariff=self.tariff,
            payment_method=None, status=status, original_duration_days=30,
            planned_start_at=now, planned_end_at=now+timedelta(days=30), current_end_at=now+timedelta(days=30),
            hourly_rate_applied=Decimal("12.00"), initial_amount=Decimal("8640.00"), total_paid_amount=Decimal("0.00"),
            currency="RUB", party_type="individual",
            party_snapshot={"full_name":"Учебный клиент", "phone":self.customer.phone,"address":{"value":"Синтетический адрес","fias_id":None}},
            lessor_snapshot={"name":"Учебный арендодатель", "address":"Синтетический адрес", "inn":"0000000000"},
            item_snapshot={"product_id":self.product.pk, "product_name":self.product.name,
                "pickup_point_id":self.point.pk,"pickup_point_name":self.point.name,"pickup_point_address":self.point.address},
            creation_key=uuid.uuid4(), initial_paid_operation_ref=None, pending_operation_ref=None,
            pending_kind=None, pending_old_end_at=None,pending_new_end_at=None,last_applied_extension_ref=None,
            requires_attention=False,attention_reason="",created_at=now,updated_at=now,
            paid_at=None,activated_at=None,completed_at=None,cancelled_at=None)
        values.update(overrides)
        if status in {"payment_pending", "paid", "active", "completed"}:
            values["payment_method"] = self.make_method(confirmed=True)
        if status == "payment_pending":
            values.update(pending_kind="initial",pending_operation_ref=uuid.uuid4())
        if status in {"paid","active","completed"}:
            values.update(paid_at=now, initial_paid_operation_ref=uuid.uuid4(),total_paid_amount=values["initial_amount"])
        if status in {"active","completed"}:
            values.update(rental=self.make_rental(reservation=values["reservation"], method=values["payment_method"], status="completed" if status=="completed" else "active"),activated_at=now)
        if status=="completed": values.update(completed_at=now)
        if status=="cancelled": values.update(cancelled_at=now)
        values.update(overrides)
        return insert_fact(RentalContract, **values)

    def make_extension(self, *, status="pending", **overrides):
        now=timezone.now()
        values=dict(contract=self.contract,old_end_at=self.contract.current_end_at,
            proposed_end_at=self.contract.current_end_at+timedelta(days=30),duration_days=30,
            amount=self.contract.initial_amount,status=status,created_at=now,
            resolved_at=None if status=="pending" else now,applied_at=now if status=="succeeded" else None)
        values.update(overrides)
        return insert_fact(RentalExtension, **values)

    def make_contract_payment(self, *, status="pending", **overrides):
        now=timezone.now()
        values=dict(contract=self.contract,extension=None,purpose="initial",payment_method=self.method,
            amount=self.contract.initial_amount,currency="RUB",idempotency_key=uuid.uuid4(),status=status,
            external_id=None,failure_code=None,created_at=now,resolved_at=None if status=="pending" else now)
        values.update(overrides)
        return insert_fact(ContractPayment, **values)

    def make_organization(self, **overrides):
        values=dict(inn="0000000000",kpp="",ogrn="0000000000000",name="Синтетическое учебное ЮЛ",legal_address="Синтетический адрес",source="dadata",fetched_at=timezone.now())
        values.update(overrides);return insert_fact(Organization, **values)

    def make_rate(self, **overrides):
        now=timezone.now();values=dict(currency="USD",rate_date=now.date(),nominal=1,value_rub=Decimal("90.00000000"),fetched_at=now)
        values.update(overrides);return insert_fact(ExchangeRate, **values)

    def make_binding(self, **overrides):
        values=dict(account=self.customer,telegram_user_id=100000001,chat_id=100000001,created_at=timezone.now(),revoked_at=None)
        values.update(overrides);return insert_fact(TelegramBinding, **values)

    def make_link_token(self, **overrides):
        now=timezone.now();values=dict(account=self.customer,token_hash=uuid.uuid4().hex*2,created_at=now,expires_at=now+timedelta(minutes=10),used_at=None,revoked_at=None)
        values.update(overrides);return insert_fact(TelegramLinkToken, **values)

    def make_document(self, **overrides):
        payment=overrides.pop("payment", None)
        if payment is None:
            contract=self.make_contract(reservation=self.make_reservation(item=self.make_item()))
            payment=self.make_contract_payment(contract=contract,status="succeeded")
        pk=uuid.uuid4();values=dict(id=pk,contract=payment.contract,payment=payment,extension=None,type="contract",
            event_key=f"contract:{payment.pk}",number="DOC-"+pk.hex.upper(),storage_path=f"{pk}.pdf",sha256="0"*64,created_at=timezone.now())
        values.update(overrides);return insert_fact(RentalDocument, **values)

    def make_notification(self, **overrides):
        values=dict(contract=self.contract,binding=overrides.pop("binding", None) or self.make_binding(),deadline_at=self.contract.current_end_at,
            type="reminder_10d",status="pending",created_at=timezone.now(),attempted_at=None,sent_at=None,
            telegram_message_id=None,error_code="",attempts=0)
        values.update(overrides);return insert_fact(RentalNotification, **values)

    def make_action(self, **overrides):
        now=timezone.now();values=dict(binding=overrides.pop("binding", None) or self.make_binding(),contract=self.contract,
            expected_current_end_at=self.contract.current_end_at,amount=self.contract.initial_amount,payment_key=uuid.uuid4(),
            expires_at=now+timedelta(minutes=10),created_at=now,status="quoted",used_at=None)
        values.update(overrides);return insert_fact(TelegramAction, **values)
