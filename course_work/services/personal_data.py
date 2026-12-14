"""What the wiki holds about one person, and its pseudonymisation (NFR-11).

Pseudonymising an account replaces its name and email by a pseudonym made from its id, which never changes, wherever
the wiki keeps them: the account, the invitations sent to the address and the count of failed sign-ins for it. The
account is deactivated and signed out. What it wrote and asked stays and points at the account, so it names the
pseudonym.

What it cannot reach: a security event of someone without an account keeps the address as given (append-only,
docs/adr/0018), so a sign-in tried with the address before the account existed, or after it was pseudonymised, keeps
it; and the text people wrote in pages or questions is not searched for a name.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from course_work.database import upkeep
from course_work.models import (
    Attachment,
    AttachmentVersion,
    ChatSession,
    FailedSignIns,
    Hub,
    HubMembership,
    Invitation,
    Page,
    PageVersion,
    QuestionRecord,
    User,
)
from course_work.schemas import UserPublic
from course_work.services.sessions import end_sessions_of
from course_work.services.two_step_sign_in import forget_remembered_browsers

# Of a question record, what an export holds: all of it but whom it names as asker, who is the person exported.
_RECORD_FIELDS = (
    "id", "hub_id", "session_id", "asked_at", "question", "answer", "end", "reason", "provider", "model", "location",
    "prompt_version", "search_ms", "first_words_ms", "total_ms", "tokens_in", "tokens_out", "found", "named",
    "invented", "removed", "reranking_scores", "given_as", "reranking_model", "checking_model", "from_memory",
    "model_answer", "answer_cut", "kept_until",
)


# What the export of another person by a system administrator says in place of what it leaves out.
NOT_INCLUDED = "Chat sessions and question records are exported only by the person themselves."


async def personal_data(session: AsyncSession, user: User, now: datetime, *, by_themselves: bool) -> dict[str, Any]:
    """What the wiki holds about `user`, in one document: the account, the memberships, the page and attachment
    versions they saved, as references, never their text, and, when `by_themselves`, their chat sessions with their
    messages and the question records of the questions they asked and still kept. A system administrator exporting
    another gets no chat and no question: those are the asker's alone (GLOSSARY "Question record"). Nothing of another
    person: not who gave a hub role, not who else wrote in a page. `session` acts for whoever exports (`act_for`)."""
    memberships = await session.execute(
        select(HubMembership, Hub.name).join(Hub, Hub.id == HubMembership.hub_id).where(HubMembership.user_id == user.id)
    )
    page_versions, attachment_versions = await _versions_saved_by(session, user.id)
    data: dict[str, Any] = {
        "account": UserPublic.model_validate(user).model_dump(mode="json"),
        "memberships": [
            {"hub_id": m.hub_id, "hub_name": name, "role": m.role, "since": m.created_at} for m, name in memberships
        ],
        "page_versions": page_versions,
        "attachment_versions": attachment_versions,
    }
    if not by_themselves:
        return {**data, "not_included": NOT_INCLUDED}
    return {**data, **await _chats_and_questions(session, user, now)}


async def _chats_and_questions(session: AsyncSession, user: User, now: datetime) -> dict[str, Any]:
    chats = await session.scalars(
        select(ChatSession)
        .where(ChatSession.user_id == user.id)
        .options(selectinload(ChatSession.messages))
        .order_by(ChatSession.created_at)
    )
    records = await session.scalars(
        select(QuestionRecord)
        .where(QuestionRecord.asker_id == user.id, QuestionRecord.kept_until > now)
        .order_by(QuestionRecord.asked_at)
    )
    return {
        "chat_sessions": [
            {
                "id": chat.id,
                "hub_id": chat.hub_id,
                "title": chat.title,
                "created_at": chat.created_at,
                "messages": [
                    {
                        "role": m.role,
                        "content": m.content,
                        "sources": m.sources,
                        "model": m.model,
                        "created_at": m.created_at,
                    }
                    for m in chat.messages
                ],
            }
            for chat in chats
        ],
        "question_records": [{field: getattr(r, field) for field in _RECORD_FIELDS} for r in records],
    }


async def _versions_saved_by(session: AsyncSession, user_id: UUID) -> tuple[list[dict], list[dict]]:
    """The page and attachment versions `user_id` saved, as references, in every hub, those they have left included:
    as upkeep, which reads no version's text (course_work.database)."""
    async with upkeep(session):
        pages = await session.execute(
            select(PageVersion.id, PageVersion.page_id, Page.hub_id, PageVersion.version_number, PageVersion.created_at)
            .join(Page, Page.id == PageVersion.page_id)
            .where(PageVersion.created_by_id == user_id)
            .order_by(PageVersion.created_at, PageVersion.version_number)
        )
        page_versions = [dict(row._mapping) for row in pages]
        attachments = await session.execute(
            select(
                AttachmentVersion.id,
                AttachmentVersion.attachment_id,
                Attachment.page_id,
                Page.hub_id,
                AttachmentVersion.version_number,
                AttachmentVersion.created_at,
            )
            .join(Attachment, Attachment.id == AttachmentVersion.attachment_id)
            .join(Page, Page.id == Attachment.page_id)
            .where(AttachmentVersion.created_by_id == user_id)
            .order_by(AttachmentVersion.created_at, AttachmentVersion.version_number)
        )
        attachment_versions = [dict(row._mapping) for row in attachments]
    return page_versions, attachment_versions


def pseudonym_of(user_id: UUID) -> tuple[str, str]:
    """The name and the email an account is pseudonymised to: the same for it every time, another's for every other."""
    return f"Former user {user_id.hex[:8]}", f"former-user-{user_id.hex}@pseudonymised.example"


async def pseudonymise(session: AsyncSession, user: User) -> None:
    """Replace `user`'s name and email by their pseudonym, and deactivate and sign them out. The caller commits."""
    name, email = pseudonym_of(user.id)
    await session.execute(update(Invitation).where(Invitation.email == user.email).values(email=email))
    await session.execute(delete(FailedSignIns).where(FailedSignIns.email == user.email))
    user.full_name, user.email = name, email
    if user.is_active:
        user.is_active = False
        await forget_remembered_browsers(session, user)
        await end_sessions_of(session, user)
