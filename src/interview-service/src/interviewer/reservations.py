"""Pure identity checks for durable gateway reservations; no model or storage I/O."""

from .configuration import digest
from .models import CreateSession, ReserveSession
from .storage import StorageConflict


def reservation_identity(request: ReserveSession) -> tuple[str, dict, CreateSession]:
    payload = request.model_dump(exclude={"idempotency_key"})
    identity = digest({"namespace": "interview_reservation_v1", "key": request.idempotency_key})
    metadata = {
        "version": "reservation_v1",
        "key_hash": identity,
        "request_hash": digest(payload),
    }
    return f"session_reserved_{identity}", metadata, CreateSession(**payload)


def check_reservation(state: dict, metadata: dict) -> None:
    if state.get("reservation") != metadata:
        raise StorageConflict(
            "This idempotency key is already reserved for different input. "
            "Use the original payload or a new key for a separate interview."
        )
