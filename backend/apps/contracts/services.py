"""Approved P1 interface. Only the advisory helper is implemented in foundation.

P2 depends on this module; this module must not import P2/P3/P4. Owners must
implement transitions before enabling HTTP routes. No external IO under locks.
"""
from django.db import connection
from django.db.transaction import TransactionManagementError


class ContractError(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(message)


def academic_mutation_lock():
    """First SQL lock in the caller's outer atomic, held until its end.

    This helper cannot prove that the caller took no earlier row locks. Every
    participating writer must follow the protocol documented in academic-contracts.
    """
    if connection.vendor != "postgresql" or not connection.in_atomic_block:
        raise TransactionManagementError("Academic mutations require PostgreSQL atomic().")
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(42612026, 1)")


def create_contract(*, customer_id, product_id, pickup_point_id, duration_days, party_type, party_input, creation_key, expected_initial_amount):
    """Reserved P1 contract; not a callable business implementation yet."""
    raise NotImplementedError("AC-P1 has not implemented create_contract.")


def get_contract(*, customer_id, contract_id):
    """Reserved P1 contract; not a callable business implementation yet."""
    raise NotImplementedError("AC-P1 has not implemented get_contract.")


def get_extension_terms(*, customer_id, contract_id):
    """Reserved P1 contract; not a callable business implementation yet."""
    raise NotImplementedError("AC-P1 has not implemented get_extension_terms.")


def lock_contract_for_payment(*, customer_id, contract_id):
    """Reserved P1 contract; not a callable business implementation yet."""
    raise NotImplementedError("AC-P1 has not implemented lock_contract_for_payment.")


def mark_payment_pending(*, contract_id, operation_id, payment_method_id, amount):
    """Reserved P1 contract; not a callable business implementation yet."""
    raise NotImplementedError("AC-P1 has not implemented mark_payment_pending.")


def confirm_initial_payment(*, contract_id, operation_id, amount, resolved_at):
    """Reserved P1 contract; not a callable business implementation yet."""
    raise NotImplementedError("AC-P1 has not implemented confirm_initial_payment.")


def reject_initial_payment(*, contract_id, operation_id, resolved_at):
    """Reserved P1 contract; not a callable business implementation yet."""
    raise NotImplementedError("AC-P1 has not implemented reject_initial_payment.")


def reserve_extension(*, contract_id, operation_id, expected_current_end_at, new_end_at, amount):
    """Reserved P1 contract; not a callable business implementation yet."""
    raise NotImplementedError("AC-P1 has not implemented reserve_extension.")


def release_extension(*, contract_id, operation_id):
    """Reserved P1 contract; not a callable business implementation yet."""
    raise NotImplementedError("AC-P1 has not implemented release_extension.")


def apply_extension(*, contract_id, operation_id, extension_id, expected_current_end_at, new_end_at, amount, resolved_at):
    """Reserved P1 contract; not a callable business implementation yet."""
    raise NotImplementedError("AC-P1 has not implemented apply_extension.")


def activate_contract(*, contract_id, rental_id):
    """Reserved P1 contract; not a callable business implementation yet."""
    raise NotImplementedError("AC-P1 has not implemented activate_contract.")


def complete_contract(*, contract_id, rental_id):
    """Reserved P1 contract; not a callable business implementation yet."""
    raise NotImplementedError("AC-P1 has not implemented complete_contract.")
