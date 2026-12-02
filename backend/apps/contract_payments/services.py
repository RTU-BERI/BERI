"""Interface declarations only; no public endpoints until owner implementation."""


def pay_contract(*, customer_id, contract_id, idempotency_key):
    raise NotImplementedError("The owning academic pool must implement pay_contract.")


def quote_extension(*, customer_id, contract_id):
    raise NotImplementedError("The owning academic pool must implement quote_extension.")


def extend_contract(*, customer_id, contract_id, expected_current_end_at, idempotency_key):
    raise NotImplementedError("The owning academic pool must implement extend_contract.")


def list_contract_payments(*, customer_id, contract_id):
    raise NotImplementedError("The owning academic pool must implement list_contract_payments.")


def list_contract_extensions(*, customer_id, contract_id):
    raise NotImplementedError("The owning academic pool must implement list_contract_extensions.")


def record_contract_payment_result(*, payment_id, result):
    raise NotImplementedError("The owning academic pool must implement record_contract_payment_result.")
