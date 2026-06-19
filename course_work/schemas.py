from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field

from course_work.models import HubRole


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    full_name: str | None = Field(default=None, max_length=200)


class UserAdminCreate(UserCreate):
    is_superuser: bool = False
    is_active: bool = True


class UserAdminUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    is_active: bool | None = None
    is_superuser: bool | None = None


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str | None
    is_active: bool
    is_superuser: bool
    created_at: datetime


class UserBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str | None


class HubCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None


class HubPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime


class HubMembershipAssign(BaseModel):
    user_id: UUID
    role: HubRole


class HubMembershipPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    hub_id: UUID
    user_id: UUID
    role: HubRole
    created_at: datetime
    updated_at: datetime


class PageCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    content: str = ""
    parent_id: UUID | None = None
    properties: dict[str, object] = Field(default_factory=dict)


class PageUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = None
    parent_id: UUID | None = None
    properties: dict[str, object] | None = None


class PagePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    hub_id: UUID
    parent_id: UUID | None
    title: str
    content: str
    properties: dict[str, object]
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
    properties: dict[str, object]
    created_by_id: UUID | None
    created_by: UserBrief | None = None
    is_latest: bool
    created_at: datetime


class AuditLogPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_user_id: UUID | None
    hub_id: UUID | None
    page_id: UUID | None
    action: str
    metadata_: dict[str, object] = Field(serialization_alias="metadata")
    created_at: datetime


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None


class GroupUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None


class GroupPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime


class GroupMemberAdd(BaseModel):
    user_id: UUID


class GroupMemberPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    group_id: UUID
    user_id: UUID
    created_at: datetime
    updated_at: datetime


class HubGroupPermissionAssign(BaseModel):
    group_id: UUID
    role: HubRole


class HubGroupPermissionPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    hub_id: UUID
    group_id: UUID
    role: HubRole
    created_at: datetime
    updated_at: datetime


class AttachmentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    page_id: UUID
    filename: str
    content_type: str
    file_size: int
    storage_path: str
    created_by_id: UUID | None
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[misc]
    @property
    def is_image(self) -> bool:
        return self.content_type.lower().startswith("image/")


class SignedUrlResponse(BaseModel):
    url: str
    expires_in: int


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=10000)
    parent_comment_id: UUID | None = None


class CommentUpdate(BaseModel):
    body: str = Field(min_length=1, max_length=10000)


class CommentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    page_id: UUID
    parent_comment_id: UUID | None
    body: str
    created_by_id: UUID | None
    created_by: UserBrief | None = None
    created_at: datetime
    updated_at: datetime


# Resolve forward references (PagePublic references AttachmentPublic above).
PagePublic.model_rebuild()
