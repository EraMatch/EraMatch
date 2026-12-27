"""Who to record as the person behind a change."""
from uuid import UUID


def person_id(user) -> UUID | None:
    """The user's row, or none for the organization admin, who signs in as the organization itself."""
    return None if user is None or user.id == user.organization_id else user.id
