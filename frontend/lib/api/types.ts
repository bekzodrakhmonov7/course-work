// Data shapes exchanged with the backend. Pure types, no behaviour.
//
// What the API takes and gives is generated from its OpenAPI document into schema.gen.ts (`npm run api:types`,
// docs/adr/0025): the names here are the frontend's for those shapes, and their documentation is the backend's. Only
// what the document cannot say is written by hand: the stream of an answer, the filters of a list, the sign-in form and
// what the client makes of an answer.

import type { components } from "./schema.gen";

type S = components["schemas"];

// ---- People, sign-in and the installation's settings ----

export type GlobalRole = S["GlobalRole"];
export type HubRole = S["HubRole"];
export type SignInAnswer = S["SignInAnswer"];
export type UserPublic = S["UserPublic"];
export type Me = S["Me"];
export type UserBrief = S["UserBrief"];
export type PeriodOfRestoring = S["PeriodOfRestoringPublic"];
export type QuestionRecordsPeriod = S["QuestionRecordsPeriodPublic"];
export type LinkLifetimes = S["LinkLifetimesPublic"];
export type SessionTimes = S["SessionTimesPublic"];
export type AttachmentLimits = S["AttachmentLimitsPublic"];
export type IndexingSettings = S["IndexingSettingsPublic"];
export type AssistantSettings = S["AssistantSettingsPublic"];
export type UsageLimits = S["UsageLimitsPublic"];
export type Lockout = S["LockoutPublic"];
export type PasswordRule = S["PasswordRulePublic"];
export type RequestLimit = S["RequestLimitPublic"];
export type LinkInterval = S["LinkIntervalPublic"];
export type MailSettings = S["MailSettingsPublic"];
export type MailSettingsChange = S["MailSettingsChange"];
export type MailTestOutcome = S["MailTestOutcome"];
export type AiNotice = S["AiNoticePublic"];
export type AiNoticeAcknowledgment = S["AiNoticeAcknowledgmentPublic"];
export type TwoStepSignInSettings = S["TwoStepSignInSettingsPublic"];
export type AuthenticatorSetUp = S["AuthenticatorSetUp"];
export type PasswordChangePayload = S["PasswordChange"];
export type PasswordResetPayload = S["PasswordResetConfirm"];
export type PasswordAndCodePayload = S["PasswordAndCode"];
export type InvitationCreatePayload = S["InvitationCreate"];
export type InvitationAcceptPayload = S["InvitationAccept"];
export type InvitationPublic = S["InvitationPublic"];
export type InvitationListed = S["InvitationListed"];
export type UserAdminUpdatePayload = S["UserAdminUpdate"];

/** What signs a person in, sent as the OAuth2 form the server takes. The address and the password go again with the
 * code: the server keeps nothing between the steps. */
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

/** What the client makes of a sign-in: the signed-in user, and what the server's answer said besides. */
export interface SignInResult {
  user: Me;
  /** Set when the sign-in used a recovery code: how many of the user's are left. */
  recoveryCodesLeft?: number;
  /** Set when the sign-in had the browser remembered: what the browser keeps and sends at later sign-ins. */
  rememberedBrowserToken?: string;
}

/** What the client makes of completing set-up: the user's recovery codes, which no later request returns. */
export interface AuthenticatorSetUpCompleted {
  recoveryCodes: string[];
}

// ---- Hubs, their models and members ----

export type HubPublic = S["HubPublic"];
export type HubRead = S["HubRead"];
export type HubCreatePayload = S["HubCreate"];
export type HubDirectoryEntry = S["HubDirectoryEntry"];
export type MyHubRole = S["MyHubRoleResponse"];
export type ModelPolicy = S["ModelPolicy"];
export type ModelChoice = S["ModelChoice"];
export type RegisteredModel = S["RegisteredModel"];
/** What a registered model is for. */
export type ModelPurpose = RegisteredModel["purpose"];
/** Where a provider runs, as the configuration declares it. */
export type ProviderLocation = RegisteredModel["location"];
export type AnsweringModel = S["AnsweringModel"];
export type HubModels = S["HubModels"];
export type HubModelsChange = S["HubModelsChange"];
export type HubMembershipPublic = S["HubMembershipPublic"];
export type HubMemberPublic = S["HubMemberPublic"];
export type HubsByUse = S["HubsByUse"];
export type ProviderPublic = S["ProviderPublic"];
export type ProviderRegistration = S["ProviderRegistration"];
export type ProviderChange = S["ProviderChange"];
export type ModelRegistration = S["ModelRegistration"];
export type ModelSaved = S["ModelSaved"];

/** A hub role for one user, named by id or by their exact email address: one of the two, which the document cannot
 * say. */
export type HubMembershipAssignPayload = { role: HubRole } & (
  | { user_id: string; email?: never }
  | { email: string; user_id?: never }
);

// ---- Pages, attachments and indexing ----

export type IndexStatus = S["IndexStatus"];
export type ScanFragment = S["FragmentPublic"];
export type IndexStatusPublic = S["IndexStatusPublic"];
export type IndexingOverviewHub = S["IndexingOverviewHub"];
export type IndexingOverview = S["IndexingOverview"];
export type AttachmentPublic = S["AttachmentPublic"];
export type AttachmentVersionPublic = S["AttachmentVersionPublic"];
export type PagePublic = S["PagePublic"];
export type PageCreatePayload = S["PageCreate"];
export type PageUpdatePayload = S["PageUpdate"];
export type PageVersionPublic = S["PageVersionPublic"];
export type NeedsAttentionEntry = S["NeedsAttentionEntry"];
export type DeletedPagePublic = S["DeletedPagePublic"];
export type DeletedPageInTree = S["DeletedPageInTree"];
export type DeletedPageRead = S["DeletedPageRead"];

// ---- Question records and the gap report ----

export type Gap = S["GapPublic"];
export type QuestionEnd = S["QuestionEnd"];
export type FoundPassage = S["FoundPassagePublic"];
export type RecordedQuote = S["RecordedQuote"];
export type RemovedSentence = S["RemovedSentence"];
export type QuestionRecordPublic = S["QuestionRecordPublic"];
export type QuestionRecordsPage = S["QuestionRecordsPage"];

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

// ---- Chat ----

export type ChatSessionPublic = S["ChatSessionPublic"];
export type ChatSessionCreatePayload = S["ChatSessionCreate"];
export type ChatMessageCreatePayload = S["ChatMessageCreate"];
export type ChatLimits = S["ChatLimits"];
export type ModelLabel = S["ModelLabel"];
/** A passage as an answer is served it, with its state worked out when served. */
export type ChatSource = S["ServedSource"];

/**
 * A quote: a sentence of the documentation word for word, served as a source whose `content` is the sentence and
 * whose `number` is its quote number, which a quote always has.
 */
export type Quote = ChatSource & { number: number };

type Quoted<Part> = Omit<Part, "quotes"> & { quotes: Quote[] };

/** One part of an answer built from quotes, in order, with those of its quotes the answer had not shown before it. */
export type AnswerPart = Quoted<S["VerifiedPart"]> | Quoted<S["RemovedPart"]> | Quoted<S["UncheckedPart"]>;

/** A message of a chat session; the parts of an answer built from quotes hold quotes, numbered. */
export type ChatMessagePublic = Omit<S["ChatMessagePublic"], "parts"> & { parts: AnswerPart[] | null };

export type ChatSessionDetailPublic = Omit<S["ChatSessionDetailPublic"], "messages"> & {
  messages: ChatMessagePublic[];
};

/**
 * One server-sent event while an answer streams, which the OpenAPI document does not hold: a `sentence` for each
 * verified sentence as it is checked, with its quote numbers and its quotes not shown before, a `removed` for each
 * removed sentence with only its quotes not shown before, an `unchecked` likewise for each sentence the checking model
 * could not check, or the one `not_found` sentence; then exactly one of `done` or `error`.
 */
export type ChatStreamEvent =
  | { type: "sentence"; content: string; quote_numbers: number[]; quotes: Quote[] }
  | { type: "removed"; quotes: Quote[] }
  | { type: "unchecked"; quotes: Quote[] }
  | { type: "not_found"; content: string }
  | { type: "done"; message_id?: string | null; grounded?: boolean | null; model?: ModelLabel | null }
  /** `model`: the label as far as the question went once it was searched (FR-19); absent before. */
  | { type: "error"; content?: string | null; model?: ModelLabel | null };

// ---- Security events and usage ----

export type SecurityEventType = S["SecurityEventType"];
export type SecurityEventObject = S["SecurityEventObject"];
export type SecurityEventOutcome = S["SecurityEventOutcome"];
export type SecurityEventPublic = S["SecurityEventPublic"];
export type SecurityEventsPage = S["SecurityEventsPage"];
export type HubUsage = S["HubUsage"];
export type PersonUsage = S["PersonUsage"];
export type Usage = S["Usage"];
export type TokensToday = S["TokensToday"];
export type UsageToday = S["UsageToday"];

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
