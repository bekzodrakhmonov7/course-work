// Data shapes exchanged with the backend. Pure types, no behaviour.

export type GlobalRole = "user" | "admin";
export type HubRole = "viewer" | "editor" | "admin";

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface UserPublic {
  id: string;
  email: string;
  full_name: string | null;
  is_active: boolean;
  role: GlobalRole;
  created_at: string;
}

export interface UserBrief {
  id: string;
  email: string;
  full_name: string | null;
}

export interface RegisterPayload {
  email: string;
  password: string;
  full_name?: string | null;
}

/** A user's change of their own password. It names no user: the session says whose it is. */
export interface PasswordChangePayload {
  current_password: string;
  new_password: string;
}

export interface SignInResult {
  token: string;
  user: UserPublic;
}

export interface HubPublic {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface HubCreatePayload {
  name: string;
  description?: string | null;
}

export interface MyHubRole {
  role: HubRole | null;
  global_role: GlobalRole;
}

export interface HubMembershipPublic {
  hub_id: string;
  user_id: string;
  role: HubRole;
  created_at: string;
  updated_at: string;
}

export interface HubMembershipAssignPayload {
  user_id: string;
  role: HubRole;
}

export interface AttachmentPublic {
  id: string;
  page_id: string;
  filename: string;
  content_type: string;
  file_size: number;
  created_by_id: string | null;
  created_at: string;
  updated_at: string;
  is_image: boolean;
}

export interface SignedUrlResponse {
  /** As the API client returns it: a URL the browser can load as it is. */
  url: string;
  expires_in: number;
}

export interface PagePublic {
  id: string;
  hub_id: string;
  parent_id: string | null;
  title: string;
  content: string;
  created_by_id: string | null;
  updated_by_id: string | null;
  created_by: UserBrief | null;
  updated_by: UserBrief | null;
  created_at: string;
  updated_at: string;
  attachments: AttachmentPublic[];
  latest_version_number?: number | null;
}

export interface PageCreatePayload {
  title: string;
  content?: string;
  parent_id?: string | null;
}

export interface PageUpdatePayload {
  title?: string;
  content?: string;
  parent_id?: string | null;
}

export interface PageVersionPublic {
  id: string;
  page_id: string;
  version_number: number;
  title: string;
  content: string;
  created_by_id: string | null;
  created_by: UserBrief | null;
  is_latest: boolean;
  created_at: string;
}

export interface UserAdminCreatePayload {
  email: string;
  password: string;
  full_name?: string | null;
  role?: GlobalRole;
  is_active?: boolean;
}

export interface InvitationCreatePayload {
  email: string;
  role?: GlobalRole;
}

/** What the invited person sends: the token from the link, their name and the password they chose. */
export interface InvitationAcceptPayload {
  token: string;
  full_name: string;
  password: string;
}

/** An invitation as the API shows it. The link and its token are never part of it. */
export interface InvitationPublic {
  id: string;
  email: string;
  role: GlobalRole;
  status: "pending" | "accepted" | "revoked";
  expires_at: string;
  created_at: string;
}

/** An invitation in the list system administrators manage: pending, and possibly expired. */
export interface InvitationListed extends InvitationPublic {
  /** Past its expiry. Not a status: an expired invitation is still pending and can be sent again. */
  expired: boolean;
  /** Whoever sent it last. They may since have been deactivated or lost the global role. */
  invited_by: UserBrief | null;
}

export interface UserAdminUpdatePayload {
  full_name?: string | null;
  is_active?: boolean;
  role?: GlobalRole;
}

export interface ChatSessionPublic {
  id: string;
  user_id: string;
  hub_id: string | null;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface ChatSource {
  chunk_id: string;
  page_id: string;
  hub_id: string;
  chunk_index: number;
  source_type: string;
  attachment_id: string | null;
  content: string;
  title: string;
}

export interface ChatMessagePublic {
  id: string;
  session_id: string;
  role: string;
  content: string;
  sources: ChatSource[] | null;
  created_at: string;
  updated_at: string;
}

export interface ChatSessionDetailPublic extends ChatSessionPublic {
  messages: ChatMessagePublic[];
}

export interface ChatSessionCreatePayload {
  title?: string | null;
  hub_id?: string | null;
}

export interface ChatMessageCreatePayload {
  content: string;
}

/**
 * One server-sent event while an answer streams. `sources` arrives first,
 * then `token`s, then exactly one of `done` or `error`.
 */
export type ChatStreamEvent =
  | { type: "sources"; sources?: ChatSource[] | null }
  | { type: "token"; content?: string | null }
  | { type: "done"; message_id?: string | null }
  | { type: "error"; content?: string | null };
