// Data shapes exchanged with the backend. Pure types, no behaviour.

export type GlobalRole = "user" | "admin";
export type HubRole = "viewer" | "editor" | "admin";

/** What sign-in answers, besides the session cookie it sets. */
export interface SignInAnswer {
  set_up_due: boolean;
  recovery_codes_left?: number | null;
  remembered_browser_token?: string | null;
}

export interface UserPublic {
  id: string;
  email: string;
  full_name: string | null;
  is_active: boolean;
  role: GlobalRole;
  created_at: string;
  /** Whether the user signs in with a code from an authenticator after the password. */
  has_authenticator: boolean;
}

/** The signed-in user as "who am I" shows them: the user, and what their session and the wiki ask of them. */
export interface Me extends UserPublic {
  /** The session is a set-up session, good for setting up an authenticator and nothing else. */
  set_up_due: boolean;
  /** The two-step sign-in requirement is `required`, so nobody may turn their authenticator off. */
  two_step_sign_in_required: boolean;
  /** The period of restoring in force: for how many days a page deleted now can be restored. */
  restorable_days: number;
}

/** The period of restoring, as system administrators read and set it: 1 to 365 whole days, never switched off. */
export interface PeriodOfRestoring {
  restorable_days: number;
}

/** For how many days a question record is kept, as system administrators read and set it: 1 to 3650 whole days. */
export interface QuestionRecordsPeriod {
  kept_days: number;
}

/**
 * How long an emailed link works, as system administrators read and set them: an invitation link 1 to 720 whole hours,
 * a password reset link 1 to 24. A link keeps the expiry it was sent with.
 */
export interface LinkLifetimes {
  invitation_hours: number;
  reset_link_hours: number;
}

/**
 * The AI notice as the signed-in user is shown it before their first question: the same text for everyone, with the
 * period of question records in force, and whether they have acknowledged it.
 */
export interface AiNotice {
  version: number;
  kept_days: number;
  title: string;
  points: string[];
  acknowledged: boolean;
}

/** A user's acknowledgment of the AI notice: when, and which notice they were shown. */
export interface AiNoticeAcknowledgment {
  acknowledged_at: string;
  version: number;
  kept_days: number;
}

/** The wiki-wide settings of two-step sign-in, as system administrators read and change them. */
export interface TwoStepSignInSettings {
  /** The two-step sign-in requirement. */
  requirement: "required" | "optional";
  /** For how many days a browser is remembered, 1 to 30; null while remembering is switched off. */
  remembered_browser_days: number | null;
}

/** What a user's authenticator app needs to be set up: the secret, and the same as the address a QR code carries. */
export interface AuthenticatorSetUp {
  secret: string;
  otpauth_uri: string;
}

export interface UserBrief {
  id: string;
  email: string;
  full_name: string | null;
}

/** A user's change of their own password. It names no user: the session says whose it is. */
export interface PasswordChangePayload {
  current_password: string;
  new_password: string;
}

/** What the person who opened a reset link sends: the token from the link and the password they chose. */
export interface PasswordResetPayload {
  token: string;
  password: string;
}

/** What signs a person in. The address and the password go again with the code: the server keeps nothing between the steps. */
export interface SignInPayload {
  email: string;
  password: string;
  /** The code from the user's authenticator, or a recovery code in its place. */
  code?: string;
  /** Asks that the browser be remembered, once a code from the authenticator is accepted. */
  remember_browser?: boolean;
  /** The token the browser kept when it was remembered for this address. */
  remembered_browser_token?: string;
}

/** What an action on one's own authenticator asks: the signed-in user's password and a code from the authenticator. */
export interface PasswordAndCodePayload {
  password: string;
  code: string;
}

export interface SignInResult {
  user: Me;
  /** Set when the sign-in used a recovery code: how many of the user's are left. */
  recoveryCodesLeft?: number;
  /** Set when the sign-in had the browser remembered: what the browser keeps and sends at later sign-ins. */
  rememberedBrowserToken?: string;
}

/** What completing set-up gives: the user's recovery codes, which no later request returns. */
export interface AuthenticatorSetUpCompleted {
  recoveryCodes: string[];
}

export interface HubPublic {
  id: string;
  name: string;
  description: string | null;
  /** When the hub was archived; null for a hub that is not archived. */
  archived_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface HubCreatePayload {
  name: string;
  description?: string | null;
  /** The user who becomes the hub's first hub administrator; may be the creator. */
  hub_administrator_id: string;
  /** The hub's model policy, which nobody changes afterwards; left out, "local only". */
  policy?: ModelPolicy;
  /** A registered embedding model the policy permits, which nobody changes afterwards; left out, the installation's
   * default. */
  embedding_model?: ModelChoice;
}

/** A hub as the hub directory shows it to system administrators: no content, no members. */
export interface HubDirectoryEntry {
  id: string;
  name: string;
  description: string | null;
  /** Whether a member with the hub role `admin` is not deactivated. */
  has_active_hub_administrator: boolean;
  /** When the hub was archived; null for a hub that is not archived. */
  archived_at: string | null;
  /** The name of the system administrator who archived it; null when the hub is not archived or that user is gone. */
  archived_by_name: string | null;
  /** Its model policy and embedding model, set when it was created. */
  policy: ModelPolicy;
  embedding_model: ModelChoice;
}

/** The caller's hub role in a hub they are a member of; a non-member is refused instead. */
export interface MyHubRole {
  role: HubRole;
}

// ---- The hub's model policy and models (FR-18) ----

/** A hub as a member reads it: with whether it is without its embedding model and its model policy, which every
 * member is shown. */
export interface HubRead extends HubPublic {
  without_embedding_model: boolean;
  policy: ModelPolicy;
}

export type ModelPolicy = "local_only" | "any_configured_provider";
/** What a registered model is for. */
export type ModelPurpose = "answering" | "embedding" | "reranking" | "verification";
/** Where a provider runs, as the configuration declares it. */
export type ProviderLocation = "on_premises" | "cloud";

/** A registered model as a hub names it: its provider's name and its own. */
export interface ModelChoice {
  provider: string;
  name: string;
}

export interface RegisteredModel extends ModelChoice {
  purpose: ModelPurpose;
  location: ProviderLocation;
}

/** A hub's answering model, named as the model in use: whether the hub follows the installation's default, which a
 * change of the configuration's default then changes, or chose it by name, which stays. */
export interface AnsweringModel extends ModelChoice {
  installation_default: boolean;
}

/** A hub's model policy and models, as its hub administrators read them. */
export interface HubModels {
  policy: ModelPolicy;
  answering_model: AnsweringModel;
  /** The installation's default answering model now, which a hub following the default answers by. */
  default_answering_model: ModelChoice;
  embedding_model: ModelChoice;
  /** The answering models the hub may choose among under its policy, switched-off providers' left out. */
  models: RegisteredModel[];
}

/** What a hub administrator changes: the answering model only, left out it stays. The policy and the embedding model
 * are set when the hub is created, and the server refuses either here. */
export interface HubModelsChange {
  /** "installation_default" follows the installation's default; a model by name stays, the default's too. */
  answering_model?: ModelChoice | "installation_default";
}

export interface HubMembershipPublic {
  hub_id: string;
  user_id: string;
  role: HubRole;
  /** Who gave the present hub role, at `updated_at`; null when not known. */
  granted_by: string | null;
  created_at: string;
  updated_at: string;
}

/** A member as the hub's list of members shows them to a hub administrator: the membership and whose it is. */
export interface HubMemberPublic extends HubMembershipPublic {
  email: string;
  full_name: string | null;
}

/** A hub role for one user, named by id or by their exact email address: one of the two. */
export type HubMembershipAssignPayload = { role: HubRole } & (
  | { user_id: string; email?: never }
  | { email: string; user_id?: never }
);

/** How far a version has come on its way to being answerable (GLOSSARY "Index status"). */
export type IndexStatus =
  | "queued"
  | "indexing"
  | "done"
  | "failed"
  | "held"
  | "rejected"
  | "skipped"
  | "not_searchable";

/** Text the content scan matched, with the passage it stood in. */
export interface ScanFragment {
  fragment: string;
  passage: string;
}

/** The index status of a version, served to editors and hub administrators only; null for a viewer. */
export interface IndexStatusPublic {
  state: IndexStatus;
  /** The version it is the index status of, which trying it again names. */
  version_id: string;
  /** When the version was saved. */
  saved_at: string;
  /** Why it failed, in words its editor can act on; null unless failed. */
  reason: string | null;
  /** Queued or indexing after an attempt that did not succeed: the wiki keeps trying. */
  delayed: boolean;
  /** When it is tried again; null unless delayed and queued. */
  next_attempt_at: string | null;
  /** What the content scan matched; empty unless held. */
  fragments: ScanFragment[];
  /** The note of the hub administrator who rejected it; null unless rejected. */
  note: string | null;
}

/** A hub as the indexing overview shows it: numbers and causes, nothing of its content (ADR-0008). */
export interface IndexingOverviewHub {
  id: string;
  /** As in the hub directory. */
  name: string;
  /** Versions whose indexing waits for a worker or is in one's hands, the delayed ones included. */
  waiting: number;
  /** Of those, the ones after an attempt that did not succeed. */
  delayed: number;
  /** Why the delayed ones are, with how many versions each reason holds back. */
  delay_reasons: { reason: string; versions: number }[];
  /** When the oldest delayed version was saved; null while none is delayed. */
  oldest_delayed_saved_at: string | null;
  /** How far a rebuild of the hub's current versions has come; null while none is in progress. */
  rebuild: { done: number; left: number } | null;
  /** Whether the hub is without its embedding model: its new versions wait for it. */
  without_embedding_model: boolean;
}

/** What system administrators see of indexing across the wiki (GLOSSARY "Indexing overview"). */
export interface IndexingOverview {
  /** Every hub, in the order of the hub directory. */
  hubs: IndexingOverviewHub[];
  /** Whether a version has been delayed for longer than `delay_notice_minutes` since its save: the notice is due. */
  delayed_too_long: boolean;
  delay_notice_minutes: number;
}

/** How many hubs answer by a provider and how many are indexed by it: counts only, no hub (ADR-0008). */
export interface HubsByUse {
  answering: number;
  embedding: number;
}

/** A provider registered in the installation's configuration, as system administrators see it: no key, no path. */
export interface ProviderPublic {
  name: string;
  location: ProviderLocation;
  models: { name: string; purpose: ModelPurpose }[];
  switched_on: boolean;
  /** The hubs that use it now. */
  hubs: HubsByUse;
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
  /** Whether its attachment type gives passages; follows from the type, nothing is stored for it. */
  is_searchable: boolean;
  /**
   * How many attachment versions it has (for a viewer, those that have been current), and the number of
   * the one answers come from; null until a version is current. Its type and size are those of its current
   * version, or of its newest while none is current.
   */
  version_count: number;
  current_version_number: number | null;
  /** Of its newest version, for editors and hub administrators; null for a viewer. */
  index_status?: IndexStatusPublic | null;
}

/** One attachment version, as the list of an attachment's versions shows it. */
export interface AttachmentVersionPublic {
  id: string;
  version_number: number;
  file_size: number;
  /** The uploader's name, their email address when they have no name; null when that user is gone. */
  uploaded_by_name: string | null;
  created_at: string;
  /** Whether it is the version answers come from. */
  is_current: boolean;
  /** For editors and hub administrators; null for a viewer. */
  index_status?: IndexStatusPublic | null;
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
  /**
   * The number of the version served. To editors and hub administrators that is the newest version, and
   * `current_version_number` the one answers come from, null while there is none. A viewer is served the current one.
   */
  latest_version_number?: number | null;
  current_version_number?: number | null;
  /** Of the newest version, for editors and hub administrators; null for a viewer. */
  index_status?: IndexStatusPublic | null;
  /**
   * For editors and hub administrators, while the page's last version was rejected: they are served, and edit from,
   * the last version not rejected. Null otherwise, and for a viewer.
   */
  rejection?: { version_number: number; note: string | null } | null;
}

/** A failed or held version on the hub's "needs attention" list, as its hub administrators are served it. */
export interface NeedsAttentionEntry {
  page_id: string;
  page_title: string;
  /** The attachment the version is of; null for a page version. */
  attachment_id: string | null;
  attachment_name: string | null;
  /** Of the page version or the attachment version: what taking it off the list names. */
  version_id: string;
  version_number: number;
  /** Null when that user is gone. */
  saved_by: UserBrief | null;
  saved_at: string;
  state: "failed" | "held";
  /** Why it failed, in words its editor can act on; null for a held version. */
  reason: string | null;
  /** What the content scan matched, each with the passage it stood in; empty for a failed version. */
  fragments: ScanFragment[];
}

/**
 * A gap of the hub's gap report, as its editors and hub administrators are served it: one question that ended "not
 * found", however many times asked; never who asked nor the time of day.
 */
export interface Gap {
  /** As written in the latest asking. */
  question: string;
  times_asked: number;
  /** The UTC day of the latest asking, `YYYY-MM-DD`. */
  last_asked_on: string;
  /** That of the latest asking. `unrelated`: nothing found relates to it; `unanswered`: what was found relates to it but does not answer it. */
  reason: "unrelated" | "unanswered";
}

/** How a question ended. */
export type QuestionEnd = "answered" | "unsupported" | "not_found" | "failed" | "stopped";

/** A passage a question record found: its page or attachment, its title now, its version and its scores. */
export interface FoundPassage {
  /** The passage's id and its 0-based position within its page text or attachment; null for an older record. */
  passage_id: string | null;
  position: number | null;
  page_id: string | null;
  attachment_id: string | null;
  /** As it is now; null, with the page or attachment and the number, once the version no longer exists. */
  title: string | null;
  version_id: string;
  version_number: number | null;
  distance: number | null;
  meaning_place: number | null;
  word_place: number | null;
}

/** A question record as a hub administrator is served it: the day, never the time of day, who asked nor the chat session. */
export interface QuestionRecordPublic {
  id: string;
  /** The UTC day it was asked, `YYYY-MM-DD`. */
  asked_on: string;
  question: string;
  /** As far as it arrived. */
  answer: string;
  end: QuestionEnd;
  reason: "unrelated" | "unanswered" | null;
  prompt_version: number | null;
  provider: string | null;
  location: ProviderLocation | null;
  model: string | null;
  search_ms: number | null;
  first_words_ms: number | null;
  total_ms: number;
  tokens_in: number | null;
  tokens_out: number | null;
  /** Best first; a passage's number is its place here counted from 1. */
  found: FoundPassage[];
  /** The numbers of the passages the answer named. */
  named: number[];
  /** The numbers the answer named that match no passage found. */
  invented: number[];
  /** The quotes the answer showed, in order; null for a record made before answers were built from quotes. */
  quotes: RecordedQuote[] | null;
  /** The sentences of the answer removed, in order; null for a record made before sentences were removed. */
  removed: RemovedSentence[] | null;
  /** The reranking model's scores of the sentences given, best first. */
  reranking_scores: number[] | null;
  reranking_model: string | null;
  checking_model: string | null;
  /** Whether the answer was given again from answer memory. */
  from_memory: boolean;
}

/** A quote a question record keeps: its quote number, its text word for word and the version it came from. */
export interface RecordedQuote {
  number: number;
  text: string;
  version_id: string | null;
  page_id: string;
  attachment_id: string | null;
}

/** A sentence of an answer a question record keeps as removed, with why and the checking model's probability. */
export interface RemovedSentence {
  text: string;
  quote_numbers: number[];
  reason: "number" | "checking" | "unchecked";
  probability: number | null;
}

export interface QuestionRecordsPage {
  records: QuestionRecordPublic[];
  page: number;
  pages: number;
  total: number;
}

/** What a hub's records are filtered by; a period is of UTC days, `YYYY-MM-DD`, both included. */
export interface QuestionRecordFilters {
  end?: QuestionEnd;
  from?: string;
  to?: string;
  page?: number;
}

/** The formats a hub's records are exported in. */
export type QuestionRecordsFormat = "csv" | "json";

/** A downloaded export of a hub's records, with the file name the server gave it. */
export interface QuestionRecordsExport {
  blob: Blob;
  filename: string;
}

/** A deleted page as the list of deleted pages shows it. */
export interface DeletedPagePublic {
  id: string;
  title: string;
  /** How many pages under it would come back with it. */
  pages_under: number;
  /** Who deleted it; null when that user is gone. */
  deleted_by: UserBrief | null;
  deleted_at: string;
  /** Until when it can be restored. */
  restorable_until: string;
  /** Whether its parent is deleted too: restoring it then puts it at the top of the hub. */
  parent_is_deleted: boolean;
  /** The title of the page it was deleted with, when it went with a page above it. */
  deleted_with: string | null;
}

/** A page under a deleted page that would come back with it, as reading the deleted page shows it. */
export interface DeletedPageInTree {
  id: string;
  title: string;
  /** Whether the caller may restore it, and so open it; it comes back with the page above it either way. */
  may_restore: boolean;
  child_pages: DeletedPageInTree[];
}

/** A deleted page as it is read before restoring it: as it was when it was deleted. No version history. */
export interface DeletedPageRead extends DeletedPagePublic {
  content: string;
  attachments: AttachmentPublic[];
  /** The pages under it that would come back with it, as a tree. */
  child_pages: DeletedPageInTree[];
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
  /** For editors and hub administrators; null for a viewer. */
  index_status?: IndexStatusPublic | null;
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
  hub_id: string;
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
  /** The passage's number, which the answer names it by, as `[2]`; null in answers stored before answers named passages. */
  number?: number | null;
  /** The page or attachment version the passage came from, and its number; null in sources stored before. */
  version_id?: string | null;
  version?: number | null;
  /**
   * Whether a newer version of its page or attachment has become current; worked out by the server each time the
   * source is served, never stored. False when the version is unknown.
   */
  outdated?: boolean;
  /**
   * Whether its page ("page", also for an attachment of a deleted page) or its attachment ("attachment") is deleted;
   * null while it is there. Worked out by the server each time the source is served.
   */
  gone?: "page" | "attachment" | null;
}

/**
 * A quote: a sentence of the documentation word for word, served as a source whose `content` is the sentence and
 * whose `number` is its quote number, with its page or attachment title, version and state.
 */
export type Quote = ChatSource & { number: number };

/**
 * One part of an answer built from quotes, in order, with those of its quotes the answer had not shown before it (a
 * quote is shown once per answer): a verified sentence with its quote numbers, or a removed sentence, or one the
 * checking model could not check, of either of which only its quotes reach the asker.
 */
export type AnswerPart =
  | { kind: "verified"; text: string; quote_numbers: number[]; quotes: Quote[] }
  | { kind: "removed"; quotes: Quote[] }
  | { kind: "unchecked"; quotes: Quote[] };

export interface ChatMessagePublic {
  id: string;
  session_id: string;
  role: string;
  content: string;
  sources: ChatSource[] | null;
  /**
   * An answer built from quotes, its parts in order; its `content` is then its sentences joined. Null (or absent) for
   * a question, a "not found" sentence and an answer stored before, which keeps `sources`.
   */
  parts?: AnswerPart[] | null;
  /**
   * Whether the answer names a passage of the hub. Null (or absent) is "not stated": a "not found" sentence, a
   * question, or an answer stored before answers named passages.
   */
  grounded?: boolean | null;
  /**
   * The model label: the model that wrote the answer and where the question went, as when it was written. Null (or
   * absent) for a question and an answer stored before labels.
   */
  model?: ModelLabel | null;
  created_at: string;
  updated_at: string;
}

/**
 * The model that wrote an answer, by its provider's name and its own (null for a "not found" sentence no model was asked
 * for), and where the question went: "cloud" when the hub's embedding model or the answering model ran at a cloud
 * provider.
 */
export interface ModelLabel {
  provider: string | null;
  name: string | null;
  location: ProviderLocation;
}

export interface ChatSessionDetailPublic extends ChatSessionPublic {
  messages: ChatMessagePublic[];
}

export interface ChatSessionCreatePayload {
  title?: string | null;
  hub_id: string;
}

export interface ChatMessageCreatePayload {
  content: string;
}

/** What the question box keeps to, as the installation sets it. */
export interface ChatLimits {
  /** The longest question, in characters. */
  question_max_chars: number;
}

/**
 * One server-sent event while an answer streams: a `sentence` for each verified sentence as it is checked, with its
 * quote numbers and its quotes not shown before, a `removed` for each removed sentence with only its quotes not shown
 * before, an `unchecked` likewise for each sentence the checking model could not check, or the one `not_found`
 * sentence; then exactly one of `done` or `error`.
 */
export type ChatStreamEvent =
  | { type: "sentence"; content: string; quote_numbers: number[]; quotes: Quote[] }
  | { type: "removed"; quotes: Quote[] }
  | { type: "unchecked"; quotes: Quote[] }
  | { type: "not_found"; content: string }
  | { type: "done"; message_id?: string | null; grounded?: boolean | null; model?: ModelLabel | null }
  /** `model`: the label as far as the question went once it was searched (FR-19); absent before. */
  | { type: "error"; content?: string | null; model?: ModelLabel | null };

/** The kinds of security event the wiki records. */
export type SecurityEventType =
  | "provider_switched_off"
  | "provider_switched_on"
  | "provider_error"
  | "sign_in_succeeded"
  | "sign_in_failed"
  | "lockout_started"
  | "unlock_link_sent"
  | "unlock_link_used"
  | "authenticator_set_up"
  | "authenticator_moved"
  | "authenticator_turned_off"
  | "authenticator_reset"
  | "recovery_code_used"
  | "recovery_codes_renewed"
  | "remembered_browsers_forgotten"
  | "two_step_sign_in_requirement_set"
  | "remembered_browsers_period_set"
  | "invitation_sent"
  | "invitation_resent"
  | "invitation_revoked"
  | "invitation_accepted"
  | "password_reset_link_sent"
  | "password_reset"
  | "password_changed"
  | "account_changed"
  | "account_pseudonymised"
  | "personal_data_exported"
  | "global_role_changed"
  | "hub_created"
  | "hub_archived"
  | "hub_brought_back"
  | "hub_role_given"
  | "member_removed"
  | "hub_model_changed"
  | "hub_access_refused"
  | "access_refused"
  | "content_flagged"
  | "held_version_approved"
  | "held_version_rejected"
  | "restoring_period_set"
  | "question_records_period_set"
  | "link_lifetimes_set"
  | "question_records_viewed"
  | "question_records_exported"
  | "gap_report_viewed"
  | "security_events_viewed"
  | "usage_viewed"
  | "attachment_downloaded"
  | "limit_refused";
export type SecurityEventObject = "provider" | "hub" | "user" | "invitation" | "page_version" | "attachment_version" | "page" | "attachment" | "chat_session";
export type SecurityEventOutcome = "success" | "failure" | "refused";

/** A security event as system administrators read it: who, what, how it ended, from where and when. */
export interface SecurityEventPublic {
  occurred_at: string;
  type: SecurityEventType;
  /** Who acted: their name, their email address when they have no name. */
  actor: { id: string; name: string; email: string } | null;
  /** The email address as given, for an event of someone without an account. */
  actor_email: string | null;
  object_type: SecurityEventObject | null;
  object_id: string | null;
  hub: { id: string; name: string } | null;
  outcome: SecurityEventOutcome;
  source_address: string | null;
  /** Short values of the event's type; never text a user wrote. */
  details: Record<string, string | number | boolean>;
}

/** A page of the security events, newest first, 50 a page; `pages` is 0 when there are none. */
export interface SecurityEventsPage {
  events: SecurityEventPublic[];
  page: number;
  pages: number;
  total: number;
}

/** A hub's usage over a period: its questions and the tokens in and out, a missing count as 0. */
export interface HubUsage {
  hub_id: string;
  name: string;
  questions: number;
  tokens_in: number;
  tokens_out: number;
}

/** A person's usage over a period, across hubs and within each hub they asked in. */
export interface PersonUsage {
  user_id: string;
  name: string;
  email: string;
  questions: number;
  tokens_in: number;
  tokens_out: number;
  per_hub: HubUsage[];
}

/**
 * Usage for system administrators, derived from the question records: every hub by name, and each person who asked.
 * Numbers and names only, never a question or an answer.
 */
export interface Usage {
  hubs: HubUsage[];
  people: PersonUsage[];
  today: UsageToday;
}

/** The tokens, in and out, a hub or a person used today (UTC); a person has their email. */
export interface TokensToday {
  id: string;
  name: string;
  email?: string | null;
  tokens: number;
}

/**
 * Today's use (UTC) against each person's daily quota and each hub's daily budget: every hub, most used first, and
 * every person who asked today. Both open again at `resets_at`, the next UTC midnight.
 */
export interface UsageToday {
  user_daily_tokens: number;
  hub_daily_tokens: number;
  resets_at: string;
  hubs: TokensToday[];
  people: TokensToday[];
}

/** The period of the usage: from inclusive, to exclusive, as ISO date-times; every record kept without either. */
export interface UsagePeriod {
  from?: string;
  to?: string;
}

/** What the security events are filtered by; a period is from inclusive, to exclusive, as ISO date-times. */
export interface SecurityEventFilters {
  type?: SecurityEventType;
  hub_id?: string;
  actor_id?: string;
  outcome?: SecurityEventOutcome;
  from?: string;
  to?: string;
  page?: number;
}
