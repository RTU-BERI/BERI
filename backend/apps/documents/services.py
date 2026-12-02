"""Interface declarations only; no public endpoints until owner implementation."""


def list_contract_documents(*, customer_id, contract_id):
    raise NotImplementedError("The owning academic pool must implement list_contract_documents.")


def get_document_for_download(*, customer_id, document_id):
    raise NotImplementedError("The owning academic pool must implement get_document_for_download.")
