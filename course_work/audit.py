from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import AuditLog


def add_audit_log(
    session: AsyncSession,
    *,
    action: str,
    actor_user_id: UUID | None,
    hub_id: UUID | None = None,
    page_id: UUID | None = None,
    metadata: dict[str, object] | None = None,
) -> None:
    session.add(
        AuditLog(
            action=action,
            actor_user_id=actor_user_id,
            hub_id=hub_id,
            page_id=page_id,
            metadata_=metadata or {},
        )
    )
