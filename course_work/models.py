import enum
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import DDL, JSON, BigInteger, Boolean, CheckConstraint, DateTime, Enum, Float, ForeignKey, Index, Integer, ScalarSelect, Select, String, Text, UniqueConstraint, Uuid, event, func, null, select, text, true
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, column_property, mapped_column, query_expression, relationship

from course_work.config import get_settings
from course_work.database import Base

MAX_EMBEDDING_DIM = 1024


class HubRole(str, enum.Enum):
    admin = "admin"
    editor = "editor"
    viewer = "viewer"


class GlobalRole(str, enum.Enum):
    user = "user"
    admin = "admin"


class InvitationStatus(str, enum.Enum):
    pending = "pending"
    accepted = "accepted"
    revoked = "revoked"


class ModelPolicy(str, enum.Enum):
    """Which providers' models a hub may use (FR-18, docs/adr/0014): set when the hub is created and never changed
    (docs/adr/0017)."""

    local_only = "local_only"
    any_configured_provider = "any_configured_provider"


class TwoStepSignInRequirement(str, enum.Enum):
    required = "required"
    optional = "optional"


class MailTls(str, enum.Enum):
    """How the wiki's connection to the mail server is encrypted: "none" sends in the clear, "starttls" upgrades the
    connection after connecting (usually port 587), "tls" connects encrypted (usually port 465)."""

    none = "none"
    starttls = "starttls"
    tls = "tls"


# For how many days a browser is remembered until a system administrator sets another period.
REMEMBERED_BROWSER_DAYS = 7


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str | None] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    role: Mapped[GlobalRole] = mapped_column(
        Enum(GlobalRole, name="global_role"), default=GlobalRole.user, server_default=GlobalRole.user.value
    )

    @hybrid_property
    def display_name(self) -> str:
        """The name a list shows them by: their full name, or their email while they have none."""
        return self.full_name or self.email

    @display_name.inplace.expression
    @classmethod
    def _display_name(cls):
        return func.coalesce(func.nullif(cls.full_name, ""), cls.email)


class Invitation(TimestampMixin, Base):
    """An offer to become a user, emailed to an address. No user exists until it is accepted."""

    __tablename__ = "invitations"
    __table_args__ = (
        # At most one pending invitation per address. An expired one is still
        # pending here: "expired" follows from `expires_at` and is not stored.
        Index("uq_invitations_pending_email", "email", unique=True, postgresql_where=text("status = 'pending'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Lowercased, as user emails are.
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[GlobalRole] = mapped_column(
        Enum(GlobalRole, name="global_role"), default=GlobalRole.user, server_default=GlobalRole.user.value
    )
    # The SHA-256 of the token in the emailed link. The token itself is never stored.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # The system administrator who sent it. The invitation belongs to the wiki
    # and outlives its sender.
    invited_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    invited_by: Mapped[User | None] = relationship()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[InvitationStatus] = mapped_column(
        Enum(InvitationStatus, name="invitation_status"),
        default=InvitationStatus.pending,
        server_default=InvitationStatus.pending.value,
    )


class PasswordReset(Base):
    """The reset link a user was last emailed. One per user: asking again replaces it, using it removes it."""

    __tablename__ = "password_resets"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    # The SHA-256 of the token in the emailed link. The token itself is never stored.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # When the link was emailed, which asking again within a minute is held against.
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LinkLifetimes(Base):
    """How long an invitation link and a reset link work, in hours, wiki-wide. One row at most, with id 1; none means
    they were never set."""

    __tablename__ = "link_lifetimes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    invitation_hours: Mapped[int] = mapped_column(Integer)
    reset_link_hours: Mapped[int] = mapped_column(Integer)


class SessionTimes(Base):
    """How long a session lasts without a request, in minutes, and at most, in hours, wiki-wide. One row at most, with
    id 1; none means they were never set."""

    __tablename__ = "session_times"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    idle_minutes: Mapped[int] = mapped_column(Integer)
    lifetime_hours: Mapped[int] = mapped_column(Integer)


class AttachmentSizeLimits(Base):
    """The largest attachment and the largest an Office file may unpack to, in MB, wiki-wide. One row at most, with id
    1; none means they were never set."""

    __tablename__ = "attachment_limits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    largest_attachment_mb: Mapped[int] = mapped_column(Integer)
    largest_unpacked_attachment_mb: Mapped[int] = mapped_column(Integer)


class IndexingSettings(Base):
    """After how many minutes a delayed version is noticed, how many versions of a hub may wait, and the passage size
    and overlap in tokens, wiki-wide. One row at most, with id 1; none means they were never set."""

    __tablename__ = "indexing_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    delay_notice_minutes: Mapped[int] = mapped_column(Integer)
    most_waiting_versions: Mapped[int] = mapped_column(Integer)
    passage_size_tokens: Mapped[int] = mapped_column(Integer)
    passage_overlap_tokens: Mapped[int] = mapped_column(Integer)


class AssistantSettings(Base):
    """What the assistant is given and waits for, wiki-wide (`services.assistant_settings`). One row at most, with id
    1; none means they were never set."""

    __tablename__ = "assistant_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    chat_exchanges_sent: Mapped[int] = mapped_column(Integer)
    sentences_given: Mapped[int] = mapped_column(Integer)
    # A row stored before the neighbours were a setting holds the default of two (migration 0069).
    neighbours_each_side: Mapped[int] = mapped_column(Integer, server_default="2")
    prompt_max_tokens: Mapped[int] = mapped_column(Integer)
    question_max_chars: Mapped[int] = mapped_column(Integer)
    answer_first_token_wait_seconds: Mapped[int] = mapped_column(Integer)
    answer_between_tokens_wait_seconds: Mapped[int] = mapped_column(Integer)


class UsageLimits(Base):
    """How much the assistant may be used, wiki-wide (`services.usage_limits`). One row at most, with id 1; none means
    they were never set."""

    __tablename__ = "usage_limits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    questions_per_minute: Mapped[int] = mapped_column(Integer)
    user_daily_tokens: Mapped[int] = mapped_column(Integer)
    hub_daily_tokens: Mapped[int] = mapped_column(Integer)


class LockoutSettings(Base):
    """How many failed sign-ins in a row, inside how many minutes, close sign-in for an address, for how many minutes,
    and how many unlock links one lockout allows, wiki-wide. One row at most, with id 1; none means they were never
    set."""

    __tablename__ = "lockout_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    failed_sign_ins: Mapped[int] = mapped_column(Integer)
    window_minutes: Mapped[int] = mapped_column(Integer)
    lockout_minutes: Mapped[int] = mapped_column(Integer)
    unlock_links_per_lockout: Mapped[int] = mapped_column(Integer)


class PasswordRuleSettings(Base):
    """The shortest and longest password that may be set, in characters, wiki-wide. One row at most, with id 1; none
    means they were never set."""

    __tablename__ = "password_rule_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    shortest: Mapped[int] = mapped_column(Integer)
    longest: Mapped[int] = mapped_column(Integer)


class RequestLimit(Base):
    """How many requests one network address may send a minute, wiki-wide. One row at most, with id 1; none means it
    was never set."""

    __tablename__ = "request_limit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    per_minute: Mapped[int] = mapped_column(Integer)


class LinkInterval(Base):
    """The shortest time, in minutes, between two emailed links of a kind to one user, wiki-wide. One row at most,
    with id 1; none means it was never set."""

    __tablename__ = "link_interval"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    minutes: Mapped[int] = mapped_column(Integer)


class MailSettings(Base):
    """The mail server the wiki sends through, wiki-wide. One row at most, with id 1; none means it was never set. The
    password is encrypted with the data keys, in base64."""

    __tablename__ = "mail_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    host: Mapped[str] = mapped_column(String(253))
    port: Mapped[int] = mapped_column(Integer)
    tls: Mapped[MailTls] = mapped_column(Enum(MailTls, native_enum=False, length=16))
    username: Mapped[str | None] = mapped_column(String(254))
    password: Mapped[str | None] = mapped_column(String(1000))
    timeout_seconds: Mapped[int] = mapped_column(Integer)
    sender: Mapped[str] = mapped_column(String(320))


class FailedSignIns(Base):
    """The failed sign-ins in a row for one email address, whether or not a user has it, and its lockout if any."""

    __tablename__ = "failed_sign_ins"

    # Lowercased, as user emails are.
    email: Mapped[str] = mapped_column(String(320), primary_key=True)
    failures: Mapped[int] = mapped_column(Integer)
    # When the first of them happened: the window they are counted in starts here.
    first_failed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Until when sign-in is closed for the address; empty while it is open.
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UnlockLink(Base):
    """The unlock link a user was last emailed. One per user: a later email replaces it, using it removes it."""

    __tablename__ = "unlock_links"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    # The SHA-256 of the token in the emailed link. The token itself is never stored.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # The end of the lockout the link belongs to.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # How many unlock links the user was emailed in that lockout, this one included.
    emails_in_lockout: Mapped[int] = mapped_column(Integer)


class Authenticator(Base):
    """The authenticator of a user, or the set-up of one that is still pending. One per user at most.

    A pending record is not an authenticator: sign-in ignores it, and beginning set-up again replaces it.
    """

    __tablename__ = "authenticators"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    # The secret the codes are worked out from, encrypted. It is never stored in the clear.
    secret_encrypted: Mapped[str] = mapped_column(String(255))
    # When the first code was accepted; empty while set-up is pending.
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The time step of the last accepted code: only a code of a later step passes, so each passes once.
    last_accepted_step: Mapped[int | None] = mapped_column(BigInteger)
    # The secret of the device the authenticator is being moved to, encrypted; it replaces
    # the secret once a first code from that device is accepted. Empty when no move is begun.
    pending_secret_encrypted: Mapped[str | None] = mapped_column(String(255))


class RecoveryCode(Base):
    """One of the recovery codes of a user's authenticator. Only its hash is kept; a used one stays, marked."""

    __tablename__ = "recovery_codes"

    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SignInSession(Base):
    """A session: a browser signed in as a user (docs/adr/0020). Only the hash of the token its cookie carries is
    here. It ends when its row goes: on sign-out, on a change or reset of the password, on deactivation, or once found
    expired."""

    __tablename__ = "sign_in_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # A set-up session: good for setting up an authenticator only.
    for_set_up_only: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # When it was opened; it lasts no longer than the session lifetime from here, however used.
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # When a request last carried it; unused for the idle timeout from here, it has ended.
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RememberedBrowser(Base):
    """A browser the user is not asked for a code in, for a time. Only the hash of the token the browser keeps is here."""

    __tablename__ = "remembered_browsers"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # When the code was entered. The period runs from here and signing in does not extend it.
    remembered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TwoStepSignInSettings(Base):
    """The wiki-wide settings of two-step sign-in. One row at most, with id 1; none means nothing was changed yet."""

    __tablename__ = "two_step_sign_in_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    # Whether two-step sign-in is required of every user: the requirement `required`, or `optional`.
    required: Mapped[bool] = mapped_column(Boolean, server_default="false")
    # For how many days a browser is remembered; empty while remembering is switched off.
    remembered_browser_days: Mapped[int | None] = mapped_column(Integer, server_default=str(REMEMBERED_BROWSER_DAYS))


# Whether the user has an authenticator, read in the same SELECT as the user.
User.has_authenticator = column_property(
    select(Authenticator.user_id)
    .where(Authenticator.user_id == User.id, Authenticator.confirmed_at.is_not(None))
    .correlate_except(Authenticator)
    .exists()
)


class Hub(TimestampMixin, Base):
    __tablename__ = "hubs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    # When the hub was archived; empty for a hub that is not archived.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The system administrator who archived it. The hub stays archived if that user is deleted.
    archived_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # Its model policy and models, each a registered provider's name and the model's name there (FR-18). An empty
    # answering model is the installation's default, which the hub follows. The policy and the embedding model are set
    # when the hub is created and never changed (docs/adr/0017); the embedding model is named, the default's too. The
    # content scan is made by the answering model.
    model_policy: Mapped[ModelPolicy] = mapped_column(
        Enum(ModelPolicy, name="model_policy"),
        default=ModelPolicy.local_only,
        server_default=ModelPolicy.local_only.value,
    )
    answering_provider: Mapped[str | None] = mapped_column(String(200))
    answering_model: Mapped[str | None] = mapped_column(String(200))
    embedding_provider: Mapped[str | None] = mapped_column(String(200))
    embedding_model: Mapped[str | None] = mapped_column(String(200))


class RegisteredProvider(Base):
    """A provider of the registry (FR-17, docs/adr/0027), in the order registered. Its kind and location never change;
    its access key is kept encrypted with the data keys, bound to its name, in base64."""

    __tablename__ = "providers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    kind: Mapped[str] = mapped_column(String(40))
    address: Mapped[str | None] = mapped_column(String(500))
    location: Mapped[str] = mapped_column(String(20))
    access_key_encrypted: Mapped[str | None] = mapped_column(Text)
    switched_on: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    models: Mapped[list["RegisteredModel"]] = relationship(
        order_by="RegisteredModel.id", cascade="all, delete-orphan", passive_deletes=True
    )

    __table_args__ = (CheckConstraint("location IN ('on_premises', 'cloud')", name="ck_providers_location"),)


class RegisteredModel(Base):
    """A model of a registered provider, in the order registered. One model of each purpose is the default at most."""

    __tablename__ = "provider_models"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("providers.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    purpose: Mapped[str] = mapped_column(String(20))
    # An embedding model's.
    dimensions: Mapped[int | None] = mapped_column(Integer)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # The reranking model's relevance limit, the checking model's checking limit.
    score_limit: Mapped[float | None] = mapped_column(Float)
    takes_no_temperature: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    no_thinking: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    __table_args__ = (
        UniqueConstraint("provider_id", "name", "purpose", name="uq_provider_models_provider_name_purpose"),
        Index("uq_provider_models_default_purpose", "purpose", unique=True, postgresql_where=text("is_default")),
    )


class SwitchedOffProvider(Base):
    """A provider switched off before the registry moved into the database: read only by the first-start import, which
    carries it over to the provider's row (`RegisteredProvider.switched_on`)."""

    __tablename__ = "switched_off_providers"

    provider: Mapped[str] = mapped_column(String(200), primary_key=True)
    # Who switched it off. The provider stays switched off if that user is deleted.
    switched_off_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    switched_off_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HubMembership(TimestampMixin, Base):
    __tablename__ = "hub_memberships"

    hub_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hubs.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[HubRole] = mapped_column(
        Enum(HubRole, name="hub_role"), default=HubRole.viewer, server_default=HubRole.viewer.value
    )
    # Who gave the member their present hub role: a hub administrator, or a system administrator naming one. None for a
    # role given before this was kept, or by a user since erased.
    granted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class PeriodOfRestoring(Base):
    """For how many days a deleted page can be restored, wiki-wide. One row at most, with id 1; none means it was never set."""

    __tablename__ = "period_of_restoring"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    days: Mapped[int] = mapped_column(Integer)


class Deletion(Base):
    """One act of deleting a page: the pages it took out of view point at it, and it goes once none is left."""

    __tablename__ = "deletions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    hub_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hubs.id", ondelete="CASCADE"), index=True)
    # Who deleted. The deletion stays if that user is deleted.
    deleted_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Whether the person who deleted was a hub administrator of the hub at that moment.
    by_hub_administrator: Mapped[bool] = mapped_column(Boolean)
    # Until when its pages can be restored: worked out once, when the page is deleted, and never changed.
    restorable_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    deleted_by: Mapped[User | None] = relationship()


class Page(TimestampMixin, Base):
    __tablename__ = "pages"
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    hub_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hubs.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True, nullable=True)
    title: Mapped[str] = mapped_column(String(255))
    content: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # The deletion the page belongs to; empty for a page that is not deleted.
    deletion_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("deletions.id"), index=True)
    # The version answers come from (docs/adr/0005): moved by the last step of a version's indexing,
    # and empty until the page's first version is indexed.
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("page_versions.id", name="fk_pages_current_version_id", use_alter=True)
    )

    # The attachments the page's attachment references show: those with a current version, for everyone
    # (docs/adr/0005); one whose first version is not current yet is unavailable there.
    # Read-only: attachments are added and removed as rows of their own, and an
    # erased page takes them along through the foreign key's ON DELETE CASCADE.
    attachments: Mapped[list["Attachment"]] = relationship(
        "Attachment",
        primaryjoin="and_(Attachment.page_id == Page.id, Attachment.current_version_id.is_not(None))",
        foreign_keys="Attachment.page_id",
        viewonly=True,
    )
    created_by: Mapped["User | None"] = relationship(foreign_keys=[created_by_id])
    updated_by: Mapped["User | None"] = relationship(foreign_keys=[updated_by_id])
    deletion: Mapped[Deletion | None] = relationship()
    current_version: Mapped["PageVersion | None"] = relationship(foreign_keys=[current_version_id], viewonly=True)


class PageVersion(Base):
    __tablename__ = "page_versions"
    __table_args__ = (UniqueConstraint("page_id", "version_number", name="uq_page_versions_page_number"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    page_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(255))
    content: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    is_latest: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Whether the version has been its page's current version; set when it becomes current, never cleared.
    has_been_current: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    created_by: Mapped["User | None"] = relationship()


Index("ix_page_versions_page_is_latest", PageVersion.page_id, PageVersion.is_latest)


class WorkState(str, enum.Enum):
    """How far a version's indexing work has come."""

    # Waiting for a worker, until `due_at`.
    queued = "queued"
    # Taken by a worker; taken again by another if it is not finished by `due_at`.
    indexing = "indexing"
    done = "done"
    # The content cannot be indexed; never tried again on its own.
    failed = "failed"
    # Overtaken by a newer version of its page or attachment before it became current; it never becomes current.
    skipped = "skipped"
    # Ended while waiting or in a worker's hands, because its page or attachment was deleted or its hub archived;
    # restoring the page or bringing the hub back writes new work.
    cancelled = "cancelled"
    # The content scan flagged the version: it waits, without limit, until a hub administrator approves it, which
    # queues the work again, or rejects it.
    held = "held"
    # A hub administrator rejected the held version: it never becomes current (GLOSSARY "Flagged version").
    rejected = "rejected"


class IndexingWork(Base):
    """The indexing of one page version or attachment version: written in the transaction that writes the
    version, done by the worker.

    It goes with its version (docs/adr/0013).
    """

    __tablename__ = "indexing_work"
    __table_args__ = (
        CheckConstraint(
            "(page_version_id IS NULL) <> (attachment_version_id IS NULL)", name="ck_indexing_work_one_version"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # The version it indexes: of a page or of an attachment, never both.
    page_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("page_versions.id", ondelete="CASCADE"), index=True
    )
    attachment_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("attachment_versions.id", ondelete="CASCADE"), index=True
    )
    state: Mapped[WorkState] = mapped_column(
        Enum(WorkState, native_enum=False, length=16), default=WorkState.queued
    )
    # A rebuild: work for a version that is already current, which makes its passages again and leaves it
    # current; otherwise the work makes a new version current.
    rebuild: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # How many times a worker took it.
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    # When a worker may take it: the next attempt, or the end of the time a worker that took it has to finish.
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Why the last attempt did not succeed; empty while none has failed.
    failure: Mapped[str | None] = mapped_column(Text)
    # Whether a hub administrator took the failure off the "needs attention" list; a later failure is on it again.
    taken_off_the_list: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # What the content scan matched, each fragment with the passage it stood in (`{"fragment", "passage"}`); empty
    # unless the scan flagged the version. Kept after the decision on it.
    fragments: Mapped[list | None] = mapped_column(JSON)
    # Whether a hub administrator approved the held version: the work then resumes at embedding, unscanned.
    approved: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # The note of the hub administrator who rejected the version, for its editor; empty if they left none.
    note: Mapped[str | None] = mapped_column(Text)

    page_version: Mapped[PageVersion | None] = relationship()


Index("ix_indexing_work_state_due_at", IndexingWork.state, IndexingWork.due_at)


# The number of the version answers come from (None while the page has none), read in the same SELECT as the page.
Page.current_version_number = column_property(
    select(PageVersion.version_number)
    .where(PageVersion.id == Page.current_version_id)
    .correlate_except(PageVersion)
    .scalar_subquery()
)


class Attachment(TimestampMixin, Base):
    """A file of a page, kept as attachment versions.

    Its type, size and bytes are those of its current version or, while it has none, of its newest
    version, which only editors and hub administrators are served.
    """

    __tablename__ = "attachments"
    __table_args__ = (UniqueConstraint("page_id", "folded_name", name="uq_attachments_page_folded_name"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    page_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    # The name as last uploaded.
    filename: Mapped[str] = mapped_column(String(255))
    # The name trimmed and folded to one letter case: what tells two names on one page apart.
    folded_name: Mapped[str] = mapped_column(Text)
    # The version answers come from and viewers are served (docs/adr/0005): moved by the last step of a
    # version's indexing, or as a version of a type that gives no passages is stored; empty until then.
    # Checked at commit, so that an attachment and its first version are written together.
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "attachment_versions.id",
            name="fk_attachments_current_version_id",
            use_alter=True,
            deferrable=True,
            initially="DEFERRED",
        )
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)

    created_by: Mapped[User | None] = relationship()


class AttachmentVersion(Base):
    """One uploaded file of an attachment. Never updated; it goes only with its attachment."""

    __tablename__ = "attachment_versions"
    __table_args__ = (
        UniqueConstraint("attachment_id", "version_number", name="uq_attachment_versions_attachment_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    attachment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("attachments.id", ondelete="CASCADE"), index=True)
    # Counted per attachment from 1.
    version_number: Mapped[int] = mapped_column(Integer)
    content_type: Mapped[str] = mapped_column(String(100))
    file_size: Mapped[int] = mapped_column(Integer)
    storage_path: Mapped[str] = mapped_column(String(500))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    # Whether the version has been its attachment's current version; set when it becomes current, never cleared.
    has_been_current: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    created_by: Mapped[User | None] = relationship()


# The database keeps a page version and an attachment version as saved, whatever the role (docs/adr/0019): an UPDATE
# raises unless it changes only `is_latest`, `has_been_current` from false to true, or `created_by_id` to NULL (its
# author deleted); a DELETE raises unless the version's page or attachment is already gone, and a TRUNCATE always
# raises. Installed by the model on `after_create` and by migration 0047, which holds a copy a test compares with
# this one.
VERSIONS_ARE_NEVER_CHANGED = (
    """CREATE FUNCTION versions_are_never_changed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF (to_jsonb(NEW) - 'is_latest' - 'has_been_current' - 'created_by_id')
                = (to_jsonb(OLD) - 'is_latest' - 'has_been_current' - 'created_by_id')
            AND (NEW.has_been_current OR NOT OLD.has_been_current)
            AND (NEW.created_by_id IS NOT DISTINCT FROM OLD.created_by_id OR NEW.created_by_id IS NULL) THEN
            RETURN NEW;
        END IF;
    ELSIF TG_OP = 'DELETE' THEN
        IF TG_TABLE_NAME = 'page_versions' THEN
            IF NOT EXISTS (SELECT FROM pages WHERE id = OLD.page_id) THEN
                RETURN OLD;
            END IF;
        ELSIF NOT EXISTS (SELECT FROM attachments WHERE id = OLD.attachment_id) THEN
            RETURN OLD;
        END IF;
    END IF;
    RAISE EXCEPTION USING MESSAGE = TG_TABLE_NAME || ': versions are never changed, ' || TG_OP || ' refused';
END
$$""",
    *(
        statement
        for table in ("page_versions", "attachment_versions")
        for statement in (
            f"CREATE TRIGGER {table}_are_never_changed BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION versions_are_never_changed()",
            f"CREATE TRIGGER {table}_are_never_truncated BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION versions_are_never_changed()",
        )
    ),
)
# The function before any table, the triggers with each table.
event.listen(Base.metadata, "before_create", DDL(VERSIONS_ARE_NEVER_CHANGED[0]))
for _statement in VERSIONS_ARE_NEVER_CHANGED[1:3]:
    event.listen(PageVersion.__table__, "after_create", DDL(_statement))
for _statement in VERSIONS_ARE_NEVER_CHANGED[3:]:
    event.listen(AttachmentVersion.__table__, "after_create", DDL(_statement))


def _of_shown_version(column):
    """A column of the attachment's current version, or of its newest while it has none, read in the same
    SELECT as the attachment."""
    return column_property(
        select(column)
        .where(AttachmentVersion.attachment_id == Attachment.id)
        .order_by(
            func.coalesce(AttachmentVersion.id == Attachment.current_version_id, False).desc(),
            AttachmentVersion.version_number.desc(),
        )
        .limit(1)
        .correlate_except(AttachmentVersion)
        .scalar_subquery()
    )


Attachment.content_type = _of_shown_version(AttachmentVersion.content_type)
Attachment.file_size = _of_shown_version(AttachmentVersion.file_size)
Attachment.storage_path = _of_shown_version(AttachmentVersion.storage_path)
# Empty while no version is current.
Attachment.current_version_number = column_property(
    select(AttachmentVersion.version_number)
    .where(AttachmentVersion.id == Attachment.current_version_id)
    .correlate_except(AttachmentVersion)
    .scalar_subquery()
)
# How many versions it has; a query for viewers counts those that have been current
# instead, with `with_expression(Attachment.version_count, VERSIONS_BEEN_CURRENT)`.
Attachment.version_count = query_expression(
    select(func.count(AttachmentVersion.id))
    .where(AttachmentVersion.attachment_id == Attachment.id)
    .correlate_except(AttachmentVersion)
    .scalar_subquery()
)
VERSIONS_BEEN_CURRENT = (
    select(func.count(AttachmentVersion.id))
    .where(AttachmentVersion.attachment_id == Attachment.id, AttachmentVersion.has_been_current.is_(True))
    .correlate_except(AttachmentVersion)
    .scalar_subquery()
)
IndexingWork.attachment_version = relationship(AttachmentVersion)


class ChunkSourceType(str, enum.Enum):
    page = "page"
    attachment = "attachment"


class PageChunk(TimestampMixin, Base):
    __tablename__ = "page_chunks"
    # Nearest passages by cosine distance without reading every vector (migration 0049). The search filters by hub,
    # model and current version as it walks the index (services/search_index/_ranking.py, hnsw.iterative_scan).
    __table_args__ = (
        Index(
            "page_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    page_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    hub_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hubs.id", ondelete="CASCADE"), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    source_type: Mapped[ChunkSourceType] = mapped_column(
        Enum(ChunkSourceType, name="chunk_source_type"),
        default=ChunkSourceType.page,
        server_default=ChunkSourceType.page.value,
    )
    attachment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("attachments.id", ondelete="CASCADE"), index=True, nullable=True
    )
    # The page version a passage of a page's text was taken from.
    page_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("page_versions.id", ondelete="CASCADE"), index=True, nullable=True
    )
    # The attachment version a passage of an attachment was taken from.
    attachment_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("attachment_versions.id", ondelete="CASCADE"), index=True, nullable=True
    )
    embedding = mapped_column(Vector(MAX_EMBEDDING_DIM), nullable=True)
    dimension: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The name of the embedding model that made the passage (docs/adr/0014); passages made before passages named it
    # name the installation's default embedding model, which made them (migration 0038).
    embedding_model: Mapped[str | None] = mapped_column(String(255))
    # The registered provider of that model, since two providers may have models of one name.
    embedding_provider: Mapped[str | None] = mapped_column(String(200))
    # The distinct words of `content`, for word search (services/search_index/_words.py).
    words: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)


# ---------- what page versions and attachment versions share ----------


@dataclass(frozen=True, eq=False)
class VersionKind:
    """A kind of version, of a page or of an attachment: where its rules, which the two kinds share, read their data
    (docs/adr/0005, docs/adr/0013). Numbered per owner, the newest supersedes, it has been current once its owner's
    pointer moved to it, and its passages and its indexing work are its own.

    version         the model of its versions
    owner           the model of what it is a version of, with the pointer `current_version_id`
    owner_column    the column of a version that names its owner
    work_column     the column of `IndexingWork` that names a version of it
    source_type     the source type of its passages
    passage_owner   the column of a passage that names its owner
    attachment_id   the attachment a version is of; null for a page version
    searchable      whether a version gives passages: true, or the content type `is_searchable` decides by
    to_page         the joins, each a target and its condition, from a version to its `Page`
    """

    version: type[Base]
    owner: type[Base]
    owner_column: Any
    work_column: Any
    source_type: "ChunkSourceType"
    passage_owner: Any
    attachment_id: Any
    searchable: Any
    to_page: tuple[tuple[Any, Any], ...]


PAGE = VersionKind(
    version=PageVersion,
    owner=Page,
    owner_column=PageVersion.page_id,
    work_column=IndexingWork.page_version_id,
    source_type=ChunkSourceType.page,
    passage_owner=PageChunk.page_id,
    attachment_id=null(),
    searchable=true(),
    to_page=((Page, Page.id == PageVersion.page_id),),
)
ATTACHMENT = VersionKind(
    version=AttachmentVersion,
    owner=Attachment,
    owner_column=AttachmentVersion.attachment_id,
    work_column=IndexingWork.attachment_version_id,
    source_type=ChunkSourceType.attachment,
    passage_owner=PageChunk.attachment_id,
    attachment_id=Attachment.id,
    searchable=AttachmentVersion.content_type,
    to_page=(
        (Attachment, Attachment.id == AttachmentVersion.attachment_id),
        (Page, Page.id == Attachment.page_id),
    ),
)
VERSION_KINDS = (PAGE, ATTACHMENT)


def kind_of(version_or_work: "PageVersion | AttachmentVersion | IndexingWork") -> VersionKind:
    """The kind of a version, or of the version indexing work is for."""
    if isinstance(version_or_work, IndexingWork):
        return PAGE if version_or_work.page_version_id is not None else ATTACHMENT
    return PAGE if isinstance(version_or_work, PageVersion) else ATTACHMENT


def version_of(work: IndexingWork) -> Any:
    """The id of the version, of a page or of an attachment, indexing work is for."""
    return work.page_version_id or work.attachment_version_id


def joined_to_page(query: Select, kind: VersionKind) -> Select:
    """`query`, which selects from versions of `kind`, joined to their pages."""
    for target, condition in kind.to_page:
        query = query.join(target, condition)
    return query


def newest_version_number(kind: VersionKind, owner_id: Any) -> ScalarSelect:
    """The number of the newest version of a page or an attachment, `kind` the kind of its versions and `owner_id`
    its id, a column or a value: the last version not rejected, since a rejected one never becomes current; None while
    it has none. Read in the same SELECT as whatever `owner_id` is a column of."""
    rejected = select(kind.work_column).where(IndexingWork.state == WorkState.rejected, kind.work_column.is_not(None))
    return (
        select(func.max(kind.version.version_number))
        .where(kind.owner_column == owner_id, kind.version.id.not_in(rejected))
        .correlate_except(kind.version)
        .scalar_subquery()
    )


# The number of the page's newest version (0 if it has none), read in the same SELECT as the page.
Page.latest_version_number = column_property(func.coalesce(newest_version_number(PAGE, Page.id), 0))


class ChatSession(TimestampMixin, Base):
    __tablename__ = "chat_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # A chat session belongs to one hub and goes with it, like the hub's pages.
    hub_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hubs.id", ondelete="CASCADE"), index=True)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)

    messages: Mapped[list["ChatMessage"]] = relationship(
        "ChatMessage", back_populates="session", cascade="all, delete-orphan", order_by="ChatMessage.created_at"
    )


class ChatMessageRole(str, enum.Enum):
    user = "user"
    assistant = "assistant"


class ChatMessage(TimestampMixin, Base):
    __tablename__ = "chat_messages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True)
    role: Mapped[ChatMessageRole] = mapped_column(Enum(ChatMessageRole, name="chat_message_role"))
    content: Mapped[str] = mapped_column(Text)
    sources: Mapped[list[dict] | None] = mapped_column(JSON, nullable=True)
    # An answer built from quotes, its parts in order (docs/adr/0023): `{"kind": "verified", "text", "quote_numbers",
    # "quotes"}`, or `{"kind": "removed", "quotes"}` for a removed sentence, the quotes being those the part showed
    # first, each a source holding its quote's verbatim text and number. None for a question, for the sentence of "not found" and for every answer stored before, which keeps
    # `sources`.
    parts: Mapped[list[dict] | None] = mapped_column(JSON, nullable=True)
    # Whether an answer names a passage of the hub; None for the sentence of "not found", for a question, and for
    # every answer stored before answers named their passages.
    grounded: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # The model label of an answer (FR-19): the answering model that wrote it, by its provider's name and its own, and
    # where the question went, "cloud" when the hub's embedding model or the answering model ran at a cloud provider,
    # else "on_premises", as they were when it was written; never changed. The model's names are None for the sentence
    # of "not found" no model was asked for, which keeps where the question went; all three are None for a question
    # and for every answer stored before.
    model_provider: Mapped[str | None] = mapped_column(String(200), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    model_location: Mapped[str | None] = mapped_column(String(16), nullable=True)

    session: Mapped["ChatSession"] = relationship("ChatSession", back_populates="messages")

    @property
    def model(self) -> dict | None:
        """The model label as one, or None where there is none."""
        if self.model_location is None:
            return None
        return {"provider": self.model_provider, "name": self.model_name, "location": self.model_location}


class QuestionEnd(str, enum.Enum):
    """How a question ended."""

    answered = "answered"
    # Answered, the answer whole, but naming an invented quote number (GLOSSARY "Invented quote number"); the asker
    # sees it as answered. A stopped or failed answer ends so whatever numbers it holds.
    unsupported = "unsupported"
    # The hub's content does not answer it; the record keeps the reason.
    not_found = "not_found"
    # The search or the answering model failed.
    failed = "failed"
    # The answer was cut short before it was whole.
    stopped = "stopped"

    @property
    def answered_whole(self) -> bool:
        """Whether the question was answered, the answer whole: "unsupported" is answered as well."""
        return self in (QuestionEnd.answered, QuestionEnd.unsupported)


class NotFoundReason(str, enum.Enum):
    """Why a question ended "not found"."""

    # Nothing found relates to the question.
    unrelated = "unrelated"
    # What was found relates to it but does not answer it.
    unanswered = "unanswered"


class QuestionRecord(Base):
    """The organisation's account of one question asked in a chat session (GLOSSARY "Question record").

    Written once, when the question ends, and never changed. It names its chat session but does not point at it: it
    stays when the asker deletes theirs, leaves the hub or is deactivated. The worker removes it for good once `kept_until` has passed.
    """

    __tablename__ = "question_records"
    # Usage and the daily limits sum a person's or a hub's records over a span of time.
    __table_args__ = (
        Index("ix_question_records_asker_id_asked_at", "asker_id", "asked_at"),
        Index("ix_question_records_hub_id_asked_at", "hub_id", "asked_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    asker_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    hub_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hubs.id"))
    # The chat session it was asked in, no foreign key: kept after the session is deleted. None for a record made
    # before it was kept.
    session_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    question: Mapped[str] = mapped_column(Text)
    # Each passage given to the answering model (since answers are built from quotes, each whose sentences were given),
    # best first, as `{"passage_id", "position", "page_version_id",
    # "attachment_version_id", "distance", "meaning_place", "word_place"}`; the passage's text is not copied. A record
    # made before the passage's id and position were kept has neither.
    found: Mapped[list] = mapped_column(JSON)
    # The answer as far as it arrived: whole unless the question was stopped or failed. For "not found", the sentence
    # of "not found" the asker saw.
    answer: Mapped[str] = mapped_column(Text)
    # What the answering model wrote of an answer that ended "not found" as it showed no quote (unanswered), its
    # `answer` being the sentence of "not found"; None for every other end, whose `answer` is the model's own, and in a
    # record made before it was kept.
    model_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The quote numbers of the quotes the answer showed, in order; in a record made before answers were built from
    # quotes, the passages the answer named, as their places in `found` counted from 1. Empty for "not found".
    named: Mapped[list] = mapped_column(JSON, default=list)
    # The numbers in square brackets outside code in the answer that match no sentence given, in order and each once
    # (GLOSSARY "Invented quote number"); in a record made before, those matching no passage in `found`.
    invented: Mapped[list] = mapped_column(JSON, default=list)
    # The quotes the answer showed, in order, each `{"number", "text", "version_id", "page_id", "attachment_id"}`: its
    # quote number, its verbatim text and the page or attachment version it came from. None in a record made before
    # answers were built from quotes.
    quotes: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # The sentences of the answer that were removed, in order, each `{"text", "quote_numbers", "reason",
    # "probability"}`: its text without its quote numbers, the quotes it named, why it was removed ("number": the
    # number rule; "checking": the checking model; "unchecked": the checking model could not be reached, so only its
    # quotes were shown) and the checking model's entailment probability (None but for "checking"). None in a record
    # made before sentences were removed.
    removed: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # The reranking model's scores of the sentences given, in the order of their quote numbers, the order of reading
    # (best first in a record made before sentences were given with their neighbours): of those it judged against the
    # relevance limit when the question ended "not found" before the answering model (docs/adr/0022). None when no
    # sentence was scored, and in a record made before the relevance limit.
    reranking_scores: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # How each sentence given was given, in the order of `reranking_scores`: "chosen", one of the best by the reranking
    # model's score, or "neighbour", a sentence next to a chosen one in its passage. None as for the scores, and in a
    # record made before sentences were given with their neighbours, whose sentences were all chosen.
    given_as: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # The name of the reranking model that scored them; None as for the scores.
    reranking_model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # The name of the checking model the answer's sentences were checked by; None when no answering model was asked,
    # and in a record made before sentences were checked.
    checking_model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # The name of the answering model; None when no model was asked.
    model: Mapped[str | None] = mapped_column(String(255))
    # Of the model asked, as its model label names them, and the version of the prompt's wording it was sent
    # (`PROMPT_VERSION`); None when no model was asked.
    provider: Mapped[str | None] = mapped_column(String(200))
    location: Mapped[str | None] = mapped_column(String(16))
    prompt_version: Mapped[int | None] = mapped_column(Integer)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Milliseconds: how long the search for passages took, and from the start of the answer until the first words
    # were sent to the asker (the sentence of "not found" included; None when none were) and until the question
    # ended. Only `total_ms` for a record made before the other two were kept.
    search_ms: Mapped[int | None] = mapped_column(Integer)
    first_words_ms: Mapped[int | None] = mapped_column(Integer)
    total_ms: Mapped[int] = mapped_column(Integer)
    # The tokens in and out as the model's provider reported them, never estimated; None when no model was asked, it
    # reported none, or the answer was cut short.
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)
    end: Mapped[QuestionEnd] = mapped_column(Enum(QuestionEnd, native_enum=False, length=16))
    # Set exactly when the question ended "not found".
    reason: Mapped[NotFoundReason | None] = mapped_column(Enum(NotFoundReason, native_enum=False, length=16))
    # Until when it is kept: the period in force when it is made, counted from `asked_at`, and never changed.
    kept_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # Whether the answer was replayed from answer memory, without the answering or checking model; false in a record
    # made before answers were remembered.
    from_memory: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Whether the answer was cut at the most tokens its answering model is asked for (`ANSWER_ROOM_TOKENS`), its last
    # sentence shown only if finished; false in a record made before answers were cut there.
    answer_cut: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class AnswerMemoryEntry(Base):
    """An answer remembered (answer memory): the first question of a chat session that ended answered, kept to be
    replayed to the same first question asked again while nothing it was keyed on changed.

    The key is a digest of the question as a gap normalises it, the hub, the answering, reranking and checking models,
    the prompt version and the passage versions given; the question itself and its asker are not kept. An entry is
    removed with the question record it was made with, once `kept_until` has passed.
    """

    __tablename__ = "answer_memory"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    hub_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hubs.id", ondelete="CASCADE"), index=True)
    # The answer as the chat session keeps it: its verified sentences joined, and its parts.
    content: Mapped[str] = mapped_column(Text)
    parts: Mapped[list] = mapped_column(JSON)
    # What the question record keeps of it, copied into the record of each answer replayed: the answer as the answering
    # model wrote it, the quote numbers of the quotes shown, the invented quote numbers, the quotes and the removed
    # sentences, as `QuestionRecord` has them.
    answer: Mapped[str] = mapped_column(Text)
    named: Mapped[list] = mapped_column(JSON)
    invented: Mapped[list] = mapped_column(JSON)
    quotes: Mapped[list] = mapped_column(JSON)
    removed: Mapped[list] = mapped_column(JSON)
    # That of the question record it was made with.
    kept_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


# The database refuses to change a question record, whatever the role (ADR-0018): an UPDATE or TRUNCATE always raises,
# a DELETE raises until `kept_until` has passed by the database's clock. Migration 0041 installs the same statements.
QUESTION_RECORDS_ARE_APPEND_ONLY = (
    """CREATE FUNCTION question_records_are_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.kept_until <= now() THEN
            RETURN OLD;
        END IF;
    END IF;
    RAISE EXCEPTION USING MESSAGE = 'question records are append-only, ' || TG_OP || ' refused (ADR-0018)';
END
$$""",
    "CREATE TRIGGER question_records_are_append_only BEFORE UPDATE OR DELETE ON question_records "
    "FOR EACH ROW EXECUTE FUNCTION question_records_are_append_only()",
    "CREATE TRIGGER question_records_are_never_truncated BEFORE TRUNCATE ON question_records "
    "FOR EACH STATEMENT EXECUTE FUNCTION question_records_are_append_only()",
)
for _statement in QUESTION_RECORDS_ARE_APPEND_ONLY:
    event.listen(QuestionRecord.__table__, "after_create", DDL(_statement))


class QuestionRecordsPeriod(Base):
    """For how many days a question record is kept, wiki-wide. One row at most, with id 1; none means it was never set."""

    __tablename__ = "question_records_period"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    days: Mapped[int] = mapped_column(Integer)


class AiNoticeAcknowledgment(Base):
    """A user's "I understand" of the AI notice: who, when, and which notice they were shown (GLOSSARY "AI notice").

    Written once and never changed; one for the whole wiki each time a user acknowledges, not one per hub or chat
    session. The worker removes it once it is not its user's latest and no question record asked under it remains.
    """

    __tablename__ = "ai_notice_acknowledgments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    acknowledged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The notice shown: the version of its text and the period of question records it named.
    version: Mapped[int] = mapped_column(Integer)
    kept_days: Mapped[int] = mapped_column(Integer)


class SecurityEventType(str, enum.Enum):
    """The kinds of security event the wiki records (FR-21, SR-14); each has its closed set of details in
    `course_work.security_events`."""

    provider_switched_off = "provider_switched_off"
    provider_switched_on = "provider_switched_on"
    # The registry changed on the administration page (docs/adr/0027).
    provider_registered = "provider_registered"
    provider_changed = "provider_changed"
    provider_removed = "provider_removed"
    model_added = "model_added"
    model_removed = "model_removed"
    # The installation's default answering or embedding model named, the relevance or checking limit set.
    default_model_set = "default_model_set"
    model_limit_set = "model_limit_set"
    # The answering model failed or did not answer in time.
    provider_error = "provider_error"
    # Signing in, lockouts and unlock links.
    sign_in_succeeded = "sign_in_succeeded"
    sign_in_failed = "sign_in_failed"
    lockout_started = "lockout_started"
    unlock_link_sent = "unlock_link_sent"
    unlock_link_used = "unlock_link_used"
    # Two-step sign-in.
    authenticator_set_up = "authenticator_set_up"
    authenticator_moved = "authenticator_moved"
    authenticator_turned_off = "authenticator_turned_off"
    authenticator_reset = "authenticator_reset"
    recovery_code_used = "recovery_code_used"
    recovery_codes_renewed = "recovery_codes_renewed"
    remembered_browsers_forgotten = "remembered_browsers_forgotten"
    two_step_sign_in_requirement_set = "two_step_sign_in_requirement_set"
    remembered_browsers_period_set = "remembered_browsers_period_set"
    # Invitations, passwords and accounts.
    invitation_sent = "invitation_sent"
    invitation_resent = "invitation_resent"
    invitation_revoked = "invitation_revoked"
    invitation_accepted = "invitation_accepted"
    password_reset_link_sent = "password_reset_link_sent"
    password_reset = "password_reset"
    password_changed = "password_changed"
    account_changed = "account_changed"
    # A system administrator replacing an account's name and email by its pseudonym (NFR-11).
    account_pseudonymised = "account_pseudonymised"
    # The personal data the wiki holds about a person downloaded (NFR-11).
    personal_data_exported = "personal_data_exported"
    global_role_changed = "global_role_changed"
    # Hubs, memberships and models.
    hub_created = "hub_created"
    hub_archived = "hub_archived"
    hub_brought_back = "hub_brought_back"
    hub_role_given = "hub_role_given"
    member_removed = "member_removed"
    hub_model_changed = "hub_model_changed"
    hub_access_refused = "hub_access_refused"
    # A request refused outside the acts of a hub: not signed in, not a system administrator, not the person, or what
    # it names not found where its address looks.
    access_refused = "access_refused"
    # The content scan.
    content_flagged = "content_flagged"
    held_version_approved = "held_version_approved"
    held_version_rejected = "held_version_rejected"
    # The periods; the period of question records is the AI notice's too.
    restoring_period_set = "restoring_period_set"
    question_records_period_set = "question_records_period_set"
    link_lifetimes_set = "link_lifetimes_set"
    session_times_set = "session_times_set"
    attachment_limits_set = "attachment_limits_set"
    indexing_settings_set = "indexing_settings_set"
    assistant_set = "assistant_set"
    usage_limits_set = "usage_limits_set"
    lockout_set = "lockout_set"
    password_rule_set = "password_rule_set"
    request_limit_set = "request_limit_set"
    link_interval_set = "link_interval_set"
    # The mail server's settings, and a test mail sent through them.
    mail_settings_set = "mail_settings_set"
    test_mail_sent = "test_mail_sent"
    # A hub administrator reading the hub's question records.
    question_records_viewed = "question_records_viewed"
    # A hub administrator downloading the hub's question records.
    question_records_exported = "question_records_exported"
    # An editor or hub administrator opening the hub's gap report.
    gap_report_viewed = "gap_report_viewed"
    # A system administrator reading the security events or the usage.
    security_events_viewed = "security_events_viewed"
    usage_viewed = "usage_viewed"
    # A member taking an attachment's bytes as a download; an image shown in a page is not one.
    attachment_downloaded = "attachment_downloaded"
    # The malware scan (docs/adr/0031): the scanner reported an attachment's bytes, or gave no verdict on them; either
    # way they were not stored or not handed over.
    malware_flagged = "malware_flagged"
    malware_scan_failed = "malware_scan_failed"
    limit_refused = "limit_refused"
    # The data keys (ADR-0026), changed by the operator: a newer key seen when the api starts, and the stored data
    # re-encrypted to the newest.
    data_key_added = "data_key_added"
    stored_data_re_encrypted = "stored_data_re_encrypted"


class SecurityEventOutcome(str, enum.Enum):
    success = "success"
    failure = "failure"
    refused = "refused"


class SecurityEventObject(str, enum.Enum):
    """What kind of thing an event is about."""

    provider = "provider"
    hub = "hub"
    user = "user"
    invitation = "invitation"
    page_version = "page_version"
    attachment_version = "attachment_version"
    page = "page"
    attachment = "attachment"
    chat_session = "chat_session"


# Security events are append-only whatever the role (docs/adr/0018): an UPDATE, a DELETE or a TRUNCATE always raises.
# Installed by the model on `after_create` and by migration 0040, which holds a copy a test compares with this one.
SECURITY_EVENTS_APPEND_ONLY = (
    """CREATE FUNCTION security_events_are_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION USING MESSAGE = 'security events are append-only: ' || TG_OP || ' refused';
END
$$""",
    """CREATE TRIGGER security_events_are_never_changed BEFORE UPDATE OR DELETE ON security_events
    FOR EACH ROW EXECUTE FUNCTION security_events_are_append_only()""",
    """CREATE TRIGGER security_events_are_never_emptied BEFORE TRUNCATE ON security_events
    FOR EACH STATEMENT EXECUTE FUNCTION security_events_are_append_only()""",
)


class SecurityEvent(Base):
    """One security event (GLOSSARY "Security event"): written once, with the act it records, and never changed or
    removed. Recorded only through `course_work.security_events`."""

    __tablename__ = "security_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # The database's clock, at the start of the transaction the event commits in.
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    event_type: Mapped[SecurityEventType] = mapped_column(Enum(SecurityEventType, native_enum=False, length=64))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    # The email address as given, for an event of someone without an account; null when `actor_id` is set.
    actor_email: Mapped[str | None] = mapped_column(String(320))
    # The operator of the installation acted, on the server rather than as a user: neither of the two above is set.
    by_operator: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    object_type: Mapped[SecurityEventObject | None] = mapped_column(
        Enum(SecurityEventObject, native_enum=False, length=32)
    )
    # A UUID, or a provider's name from the configuration.
    object_id: Mapped[str | None] = mapped_column(String(200))
    hub_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hubs.id"), index=True)
    outcome: Mapped[SecurityEventOutcome] = mapped_column(Enum(SecurityEventOutcome, native_enum=False, length=16))
    source_address: Mapped[str | None] = mapped_column(String(64))
    # Short values of the closed set of the event's type; never text a user wrote.
    details: Mapped[dict] = mapped_column(JSON, default=dict)


for _statement in SECURITY_EVENTS_APPEND_ONLY:
    event.listen(SecurityEvent.__table__, "after_create", DDL(_statement))


class UnsentSecurityEvent(Base):
    """A security event not yet sent to the log destination (GLOSSARY "Log destination", docs/adr/0032): written with
    its event by `course_work.security_events`, removed by the worker once the destination has taken the event. The
    event itself is never touched."""

    __tablename__ = "unsent_security_events"

    # The number of the event (`security_events.id`). Not a foreign key: nothing of this table may stand between the
    # events and the triggers that keep them (docs/adr/0018), which a TRUNCATE of a referenced table would not reach.
    event_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
