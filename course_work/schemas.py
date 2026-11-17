from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field, model_validator

from course_work.models import GlobalRole, HubMembership, HubRole, User
from course_work.services.attachments import is_image


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    full_name: str | None = Field(default=None, max_length=200)


class UserAdminCreate(UserCreate):
    role: GlobalRole = GlobalRole.user
    is_active: bool = True


class UserAdminUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    is_active: bool | None = None
    role: GlobalRole | None = None


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str | None
    is_active: bool
    role: GlobalRole
    created_at: datetime


class UserBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str | None


class HubCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    # The user who becomes the hub's first hub administrator; may be the creator.
    hub_administrator_id: UUID


class HubPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime


class HubDirectoryEntry(BaseModel):
    """A hub as the hub directory shows it to system administrators: no content, no members."""

    id: UUID
    name: str
    description: str | None
    has_active_hub_administrator: bool


class HubAdministratorNomination(BaseModel):
    """The user a system administrator names hub administrator of a hub without an active one."""

    user_id: UUID


class HubMembershipAssign(BaseModel):
    """A hub role for one user, named by `user_id` or by their exact email address: one of the two."""

    user_id: UUID | None = None
    email: str | None = Field(default=None, max_length=320)
    role: HubRole

    @model_validator(mode="after")
    def _names_one_user(self) -> Self:
        if (self.user_id is None) == (self.email is None):
            raise ValueError("Name the user by user_id or by email, not both.")
        return self


class HubMembershipPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    hub_id: UUID
    user_id: UUID
    role: HubRole
    created_at: datetime
    updated_at: datetime


class HubMemberPublic(HubMembershipPublic):
    """A member as the hub's list of members shows them to a hub administrator: the membership and whose it is."""

    email: EmailStr
    full_name: str | None

    @classmethod
    def of(cls, membership: HubMembership, user: User) -> Self:
        return cls(
            **HubMembershipPublic.model_validate(membership).model_dump(),
            email=user.email,
            full_name=user.full_name,
        )


class PageCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    content: str = ""
    parent_id: UUID | None = None


class PageUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = None
    parent_id: UUID | None = None


class PagePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    hub_id: UUID
    parent_id: UUID | None
    title: str
    content: str
    created_by_id: UUID | None
    updated_by_id: UUID | None
    created_by: UserBrief | None = None
    updated_by: UserBrief | None = None
    created_at: datetime
    updated_at: datetime
    attachments: list["AttachmentPublic"] = Field(default_factory=list)
    latest_version_number: int | None = None


class PageVersionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    page_id: UUID
    version_number: int
    title: str
    content: str
    created_by_id: UUID | None
    created_by: UserBrief | None = None
    is_latest: bool
    created_at: datetime


class AttachmentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    page_id: UUID
    filename: str
    content_type: str
    file_size: int
    created_by_id: UUID | None
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[misc]
    @property
    def is_image(self) -> bool:
        return is_image(self.content_type)


class SignedUrlResponse(BaseModel):
    url: str
    """A path from the API root. The client puts its own base URL in front of it."""
    expires_in: int


class MyHubRoleResponse(BaseModel):
    role: HubRole


class ChatSessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    hub_id: UUID


class ChatSessionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    hub_id: UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class ChatMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=50000)


class ChatSource(BaseModel):
    chunk_id: UUID
    page_id: UUID
    hub_id: UUID
    chunk_index: int
    source_type: str
    attachment_id: UUID | None = None
    content: str = Field(max_length=2000)
    title: str = "Unknown"


class ChatMessagePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    session_id: UUID
    role: str
    content: str
    sources: list[ChatSource] | None = None
    created_at: datetime
    updated_at: datetime


class ChatSessionDetailPublic(ChatSessionPublic):
    messages: list[ChatMessagePublic] = Field(default_factory=list)


class ChatStreamEvent(BaseModel):
    type: str  # "token", "sources", "done", "error"
    content: str | None = None
    message_id: UUID | None = None
    sources: list[ChatSource] | None = None


class ReindexResult(BaseModel):
    page_id: UUID
    status: str  # "ok" | "error"
    chunks: int | None = None
    error: str | None = None


class ReindexResponse(BaseModel):
    total_pages: int
    reindexed: int
    failed: int
    results: list[ReindexResult]


# Resolve forward references (PagePublic references AttachmentPublic above).
PagePublic.model_rebuild()
