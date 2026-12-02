"""Interface declarations only; no public endpoints until owner implementation."""


def get_organization_snapshot(organization_id):
    raise NotImplementedError("The owning academic pool must implement get_organization_snapshot.")


def verify_address_token(token):
    raise NotImplementedError("The owning academic pool must implement verify_address_token.")
