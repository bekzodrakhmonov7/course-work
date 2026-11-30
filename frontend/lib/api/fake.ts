import { pagesUnder, RESTORABLE_DAYS, restorableUntil } from "../deleted-pages";
import { PASSWORD_REFUSALS, refusedRequirement, type PasswordOwner } from "../password-rule";
import { foldedName } from "../attachment-types";
import { displayName } from "../utils";
import {
  ADDRESS_RATE,
  AI_NOTICE_CHANGED,
  AI_NOTICE_NOT_ACKNOWLEDGED,
  ApiError,
  CODE_NEEDED,
  HUB_DAILY_TOKENS,
  limitRefusal,
  LOCKOUT,
  QUESTION_LENGTH,
  QUESTION_RATE,
  SET_UP_DUE,
  USER_DAILY_TOKENS,
  USER_DEACTIVATED,
} from "./errors";
import type { ApiClient } from "./client";
import { judgeUpload } from "./fake-uploads";
import type {
  AiNotice,
  AttachmentPublic,
  AttachmentVersionPublic,
  AuthenticatorSetUp,
  ChatMessagePublic,
  ChatSessionPublic,
  ChatSource,
  ChatStreamEvent,
  Quote,
  DeletedPageInTree,
  DeletedPagePublic,
  DeletedPageRead,
  Gap,
  QuestionRecordPublic,
  HubDirectoryEntry,
  HubMemberPublic,
  HubMembershipPublic,
  HubModels,
  HubPublic,
  HubRead,
  HubRole,
  IndexStatus,
  IndexStatusPublic,
  IndexingOverviewHub,
  InvitationPublic,
  LinkLifetimes,
  Me,
  ModelChoice,
  ModelLabel,
  MyHubRole,
  NeedsAttentionEntry,
  RegisteredModel,
  UserBrief,
  PagePublic,
  PageVersionPublic,
  ProviderPublic,
  SecurityEventPublic,
  SecurityEventType,
  Usage,
  UserPublic,
} from "./types";

/**
 * In-memory adapter for the ApiClient seam. Pages render against it in tests
 * without a backend. State is plain arrays you can seed and inspect.
 */
/** One act of deleting a page, as the fake keeps it. The pages it took out of view are in `deletedPages`. */
export interface FakeDeletion {
  id: string;
  hub_id: string;
  deleted_by: UserBrief | null;
  deleted_at: string;
  by_hub_administrator: boolean;
  restorable_until: string;
}

/** An invitation as the fake keeps it: with its sender. Whether it is expired follows from `expires_at`. */
export type FakeInvitation = InvitationPublic & { invited_by: UserBrief | null };

export interface FakeApiState {
  currentUser: UserPublic | null;
  users: UserPublic[];
  invitations: FakeInvitation[];
  /** The token each invitation link carries, to the id of its invitation. Seed it: the API never shows a token. */
  invitationTokens: Record<string, string>;
  /** The token each usable reset link carries, to the id of its user. Seed it: the API never shows a token. */
  resetTokens: Record<string, string>;
  /** Every address a reset link was asked for, whether or not it belongs to a user. */
  passwordResetRequests: string[];
  /** The token each usable unlock link carries, to the id of its user. Seed it: the API never shows a token. */
  unlockTokens: Record<string, string>;
  /** Every address an unlock link was asked for, as it was typed, whether or not it is locked out or a user's. */
  unlockLinkRequests: string[];
  /**
   * The failed sign-ins in a row of each lowercased address, whether or not it belongs to a user:
   * how many, when the first happened, and until when the address is locked out (times in ms).
   */
  failedSignIns: Record<string, { failures: number; firstFailedAt: number; lockedUntil: number | null }>;
  hubs: HubPublic[];
  /** Every page, deleted or not. A page is deleted while `deletedPages` names its deletion. */
  pages: PagePublic[];
  deletions: FakeDeletion[];
  /** The id of the deletion each deleted page belongs to, by the page's id. */
  deletedPages: Record<string, string>;
  versions: PageVersionPublic[];
  /**
   * What a viewer is served of each page whose newest version is not current yet: its current version, when and by
   * whom it was saved, or null while it has none. A page not named here is current at its newest version.
   * `makeCurrent` empties it.
   */
  currentVersions: Record<
    string,
    | ({ version_number: number; content: string } & Partial<Pick<PagePublic, "updated_at" | "updated_by_id" | "updated_by">>)
    | null
  >;
  /** The ids of the page versions that have not been current: saved since the last `makeCurrent`, or skipped. */
  neverCurrent: string[];
  members: HubMembershipPublic[];
  /** The id of the user who archived each archived hub, by the hub's id. */
  archivedBy: Record<string, string>;
  attachments: AttachmentPublic[];
  /**
   * The versions of each attachment, newest first, by the attachment's id. An attachment seeded without
   * any has one: version 1, current, as large as the attachment.
   */
  attachmentVersions: Record<string, AttachmentVersionPublic[]>;
  /**
   * The bytes of each uploaded attachment version, by `attachmentBytesKey`. A version seeded without any
   * downloads as the attachment's name.
   */
  attachmentBytes: Record<string, Blob>;
  sessions: ChatSessionPublic[];
  messages: ChatMessagePublic[];
  /** Events the assistant streams back for every sent message. */
  chatReplies: ChatStreamEvent[];
  /** While set, a question is refused by the limit per network address until this time (ISO-8601, UTC). */
  refusedByAddressRateUntil: string | null;
  /** While set, a question is refused by the questions per minute, 20 asked, until this time (ISO-8601, UTC). */
  refusedByQuestionRateUntil: string | null;
  /** The longest question, in characters, as the installation sets it. */
  questionMaxChars: number;
  /** While set, a question is refused by the person's or the hub's tokens of the day until this time (ISO-8601, UTC). */
  refusedByDailyTokens: { code: typeof USER_DAILY_TOKENS | typeof HUB_DAILY_TOKENS; until: string } | null;
  /** The one password every user signs in with; a change of password replaces it. */
  signInPassword: string;
  /** Passwords refused as being on the list of unsafe passwords. */
  unsafePasswords: string[];
  /** The one code every authenticator shows now. It is not spent by use, as a real one is. */
  authenticatorCode: string;
  /** The secret every set-up answers with. */
  authenticatorSecret: string;
  /** The ids of the users whose set-up of an authenticator is pending. */
  authenticatorSetUpsBegun: string[];
  /** The recovery codes each user has left, by the user's id. */
  recoveryCodes: Record<string, string[]>;
  /**
   * The tokens of each user's remembered browsers, by the user's id.
   * shortcut: the fake has no clock, a browser stays remembered until forgotten or remembering is switched off; give it one when a page shows the period ending.
   */
  rememberedBrowsers: Record<string, string[]>;
  /** For how many days a browser is remembered; null while remembering is switched off. */
  rememberedBrowserDays: number | null;
  /** The two-step sign-in requirement. */
  requirement: "required" | "optional";
  /** The period of restoring: for how many days a page deleted now can be restored. */
  restorableDays: number;
  /**
   * For how many days a question record is kept.
   * shortcut: the fake keeps no question records, only the period; give it records when a page shows them.
   */
  questionRecordsKeptDays: number;
  /** How long an invitation link and a reset link work, which a link is given when it is sent. */
  linkLifetimes: LinkLifetimes;
  /**
   * The ids of the users who have not acknowledged the AI notice as it is now; acknowledging takes a user off. A test
   * that changes `questionRecordsKeptDays` after a user acknowledged puts them on, as the server would.
   * shortcut: everyone else counts as having acknowledged, so a test seeds only the newcomer; the fake keeps no
   * acknowledgment records.
   */
  aiNoticeNotAcknowledgedBy: string[];
  /**
   * What the indexing overview says of each hub, by the hub's id; a hub not named here has nothing waiting. Seed it:
   * the fake keeps no indexing work; what an entry leaves out is nothing. The notice is due once an
   * `oldest_delayed_saved_at` is over 15 minutes ago.
   */
  indexing: Record<string, Partial<Omit<IndexingOverviewHub, "id" | "name" | "without_embedding_model">>>;
  /** How many times delayed work was hurried. */
  hurried: number;
  /** The gap report of each hub, by the hub's id, already grouped and ordered as the server serves it. Seed it: the fake keeps no question records. */
  gapReports: Record<string, Gap[]>;
  /**
   * The question records of each hub, by the hub's id, newest first as the server serves them. Seed it: asking in the
   * fake makes no record. Reading a page of them records its `question_records_viewed` event, as the server does.
   */
  questionRecords: Record<string, QuestionRecordPublic[]>;
  /**
   * The registered providers, in the configuration's order, with the hubs using each. Seed it: the fake keeps no
   * hub's models. Switching a cloud provider off moves its counts to the first on-premises provider, the defaults'.
   */
  providers: ProviderPublic[];
  /**
   * The security events, oldest first, as recorded; served newest first, 50 a page. Seed it; switching a provider off
   * and on records its event here, as the server does.
   */
  securityEvents: SecurityEventPublic[];
  /** The usage served to a system administrator, whatever the period. Seed it: the fake keeps no question records. */
  usage: Usage;
  /** Whether the session of `currentUser` is a set-up session: good for setting up an authenticator and nothing else. */
  setUpSession: boolean;
  /**
   * The registered models, in the order of the configuration; the first on-premises one of each purpose is the default.
   * A model is switched off with its provider in `providers`, a provider not named there being switched on; switching
   * it off gives the hubs of `hubModels` that use it the defaults, as the server does.
   */
  registeredModels: RegisteredModel[];
  /** Each hub's model settings, by the hub's id; a hub not named here has `fakeHubModels()`. */
  hubModels: Record<string, FakeHubModels>;
}

/** A hub's model settings as the fake keeps them: what a hub administrator reads, but the models it may choose and the
 * default's name, its answering model being "installation_default" while it follows the default, as the server keeps
 * it. */
export type FakeHubModels = Omit<HubModels, "models" | "answering_model" | "default_answering_model"> & {
  answering_model: ModelChoice | "installation_default";
};

export interface FakeApi extends ApiClient {
  state: FakeApiState;
  /**
   * The worker's step: the newest version of every page and of every attachment becomes current, unless its indexing
   * failed or the content scan holds it. A version saved before it on the same page or attachment and not current yet
   * is skipped: it never becomes current. A version waits until then with the index status "queued"; a test makes one
   * fail, or be held with the fragments the scan matched, by setting its status.
   */
  makeCurrent: () => void;
}

/** Where `FakeApiState.attachmentBytes` keeps the bytes of one attachment version. */
export const attachmentBytesKey = (attachmentId: string, versionNumber: number) => `${attachmentId}/${versionNumber}`;

const now = () => new Date().toISOString();
/** The server's refusal of a question, and the note an answer stops with, in a hub without its embedding model. */
export const HUB_WITHOUT_EMBEDDING_MODEL = "The hub's search is unavailable: a system administrator can restore it";
/** The indexing overview's entry of a hub with nothing waiting. */
const NOTHING_WAITING: Omit<IndexingOverviewHub, "id" | "name" | "without_embedding_model"> = {
  waiting: 0,
  delayed: 0,
  delay_reasons: [],
  oldest_delayed_saved_at: null,
  rebuild: null,
};
/** After how many minutes of a delay system administrators see the notice: the installation's default. */
const DELAY_NOTICE_MINUTES = 15;
/** The index status of the version `of` names, saved when it says, that has come as far as `state`, never delayed. */
const indexStatus = (state: IndexStatus, of: { version_id: string; saved_at: string }): IndexStatusPublic => ({
  state,
  version_id: of.version_id,
  saved_at: of.saved_at,
  reason: null,
  delayed: false,
  next_attempt_at: null,
  fragments: [],
  note: null,
});
/** What a viewer is served of a page, an attachment or a version: no index status. */
function withoutIndexStatus<T extends { index_status?: IndexStatusPublic | null }>(served: T): T {
  const { index_status: _left_out, ...rest } = served;
  return rest as T;
}
/** Whether the version's work waits for the worker. */
const isWaiting = (status: IndexStatusPublic | null | undefined): boolean =>
  status?.state === "queued" || status?.state === "indexing";
/**
 * The newest of the versions of a page or an attachment: the last one not rejected, since a rejected one never becomes
 * current, as on the server; undefined while each was.
 */
const newestOf = <V extends { version_number: number; index_status?: IndexStatusPublic | null }>(
  versions: V[]
): V | undefined =>
  versions
    .filter((v) => v.index_status?.state !== "rejected")
    .reduce<V | undefined>((found, v) => (found && found.version_number > v.version_number ? found : v), undefined);
let seq = 0;
const nextId = (prefix: string) => `${prefix}-${++seq}`;

export function fakeUser(overrides: Partial<UserPublic> = {}): UserPublic {
  return {
    id: nextId("user"),
    email: "someone@example.com",
    full_name: "Someone",
    is_active: true,
    role: "user",
    created_at: now(),
    has_authenticator: false,
    ...overrides,
  };
}

const HOUR_MS = 60 * 60 * 1000;
// The lockout's numbers, as the backend has them.
const FAILED_SIGN_INS_FOR_A_LOCKOUT = 5;
const FAILED_SIGN_IN_WINDOW_MS = 15 * 60 * 1000;
const LOCKOUT_LENGTH_MS = 15 * 60 * 1000;
const LAST_ACTIVE_HUB_ADMINISTRATOR =
  "This is the hub's last active hub administrator. Name another hub administrator first.";
const briefOf = (user: UserPublic): UserBrief => ({ id: user.id, email: user.email, full_name: user.full_name });

export function fakeInvitation(overrides: Partial<FakeInvitation> = {}): FakeInvitation {
  return {
    id: nextId("invitation"),
    email: "invited@example.com",
    role: "user",
    status: "pending",
    expires_at: new Date(Date.now() + 72 * HOUR_MS).toISOString(),
    created_at: now(),
    invited_by: null,
    ...overrides,
  };
}

export function fakeHub(overrides: Partial<HubPublic> = {}): HubPublic {
  return {
    id: nextId("hub"),
    name: "Hub",
    description: null,
    archived_at: null,
    created_at: now(),
    updated_at: now(),
    ...overrides,
  };
}

/** A question record as the server serves it to a hub administrator: an answered question, unless overridden. */
export function fakeQuestionRecord(overrides: Partial<QuestionRecordPublic> = {}): QuestionRecordPublic {
  return {
    id: nextId("record"),
    asked_on: "2026-11-17",
    question: "What is the handbook?",
    answer: "The handbook [1].",
    end: "answered",
    reason: null,
    prompt_version: 1,
    provider: "local",
    location: "on_premises",
    model: "local-answering",
    search_ms: 12,
    first_words_ms: 340,
    total_ms: 1200,
    tokens_in: null,
    tokens_out: null,
    found: [],
    named: [],
    invented: [],
    quotes: [],
    removed: [],
    reranking_scores: [],
    reranking_model: "local-reranking",
    checking_model: "local-checking",
    from_memory: false,
    ...overrides,
  };
}

/** A hub's records as the server exports them in CSV: one row each, lists as JSON text, UTF-8 with a BOM. */
function recordsAsCsv(records: QuestionRecordPublic[]): string {
  const fields = Object.keys(fakeQuestionRecord()) as (keyof QuestionRecordPublic)[];
  const cell = (value: unknown) => {
    // A list as JSON text; a truth value as Python writes it, as the server does.
    const raw =
      value === null
        ? ""
        : Array.isArray(value)
          ? JSON.stringify(value)
          : typeof value === "boolean"
            ? (value ? "True" : "False")
            : String(value);
    // A text a spreadsheet would run as a formula goes after an apostrophe, as the server writes it.
    const text = typeof value === "string" && /^[=+\-@\t\r]/.test(value) ? `'${raw}` : raw;
    return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  const rows = [fields.join(","), ...records.map((r) => fields.map((f) => cell(r[f])).join(","))];
  return `﻿${rows.join("\r\n")}\r\n`;
}

/**
 * The answer to a question that ends "not found" with no model asked, as the server streams it: the sentence alone, with
 * no sources, labelled with where the question went, the on-premises default embedding model's.
 */
export function notFoundAnswer(hubName: string): ChatStreamEvent[] {
  return [
    { type: "not_found", content: `I couldn't find an answer to this in the "${hubName}" hub.` },
    { type: "done", model: { provider: null, name: null, location: "on_premises" } },
  ];
}

/** A passage as a source under an answer. */
export function fakeChatSource(overrides: Partial<ChatSource> = {}): ChatSource {
  return {
    chunk_id: "chunk-1",
    page_id: "page-1",
    hub_id: "hub-1",
    chunk_index: 0,
    source_type: "page",
    attachment_id: null,
    content: "",
    title: "Page",
    number: 1,
    ...overrides,
  };
}

/** The model label of the answers the fake streams: the installation's default answering model, on-premises. */
const ANSWERED_BY: ModelLabel = { provider: "local", name: "local-answering", location: "on_premises" };

/** A quote: a sentence of a page word for word, with its quote number. */
export function fakeQuote(number: number, content: string, overrides: Partial<Quote> = {}): Quote {
  return { ...fakeChatSource({ chunk_id: `chunk-${number}`, content, version: 1 }), number, ...overrides };
}

/**
 * An answer built from quotes, as the server streams it: each sentence with its quote numbers and those of its quotes
 * not shown before (`sentences`: text, quote numbers, quotes), or a removed sentence with only those quotes
 * (`{ removed: quotes }`), then `done`.
 */
export function quotedAnswer(
  sentences: ([string, number[], Quote[]] | { removed: Quote[] } | { unchecked: Quote[] })[],
): ChatStreamEvent[] {
  return [
    ...sentences.map((s): ChatStreamEvent => {
      if ("removed" in s) return { type: "removed", quotes: s.removed };
      if ("unchecked" in s) return { type: "unchecked", quotes: s.unchecked };
      const [content, quote_numbers, quotes] = s;
      return { type: "sentence", content, quote_numbers, quotes };
    }),
    { type: "done", grounded: true, model: ANSWERED_BY },
  ];
}

/** The version of the AI notice, as the server has it now. */
const AI_NOTICE_VERSION = 3;

/** The AI notice as the server words it, with the period `keptDays`. */
export function fakeAiNotice(keptDays: number, acknowledged: boolean): AiNotice {
  return {
    version: AI_NOTICE_VERSION,
    kept_days: keptDays,
    title: "Before you ask",
    points: [
      "Answers are written by an AI from this hub's pages. They can be wrong or miss something. Before you act on " +
        "anything important, open the source under the answer or ask a person.",
      `Every question and its answer are kept as a record for ${keptDays} days, even if you delete the chat.`,
      "The hub's administrators may read questions and answers to improve the documentation, and its editors the " +
        "questions that went unanswered; your name is never shown beside a question. System administrators see only " +
        "how many questions you asked and how many tokens their answers used.",
      "Records are used to improve the documentation and the assistant, never to judge you.",
      "Do not put anything personal in a question.",
    ],
    acknowledged,
  };
}

/** A membership to seed `state.members` with: the user has this hub role in the hub. */
export function fakeMembership(hubId: string, userId: string, role: HubRole = "viewer"): HubMembershipPublic {
  return { hub_id: hubId, user_id: userId, role, granted_by: null, created_at: now(), updated_at: now() };
}

export function fakePage(overrides: Partial<PagePublic> = {}): PagePublic {
  // Seeded current at its newest version unless told otherwise.
  const latest = overrides.latest_version_number ?? 1;
  return {
    id: nextId("page"),
    hub_id: "hub-1",
    parent_id: null,
    title: "Page",
    content: "<p></p>",
    created_by_id: null,
    updated_by_id: null,
    created_by: null,
    updated_by: null,
    created_at: now(),
    updated_at: now(),
    attachments: [],
    latest_version_number: latest,
    current_version_number: latest,
    ...overrides,
  };
}

export function fakeVersion(overrides: Partial<PageVersionPublic> = {}): PageVersionPublic {
  return {
    id: nextId("ver"),
    page_id: "page-1",
    version_number: 1,
    title: "Page",
    content: "<p></p>",
    created_by_id: null,
    created_by: null,
    is_latest: true,
    created_at: now(),
    ...overrides,
  };
}

/** The models the fake registers: an on-premises provider "local" and a cloud provider "cloud". */
export const FAKE_REGISTERED_MODELS: RegisteredModel[] = [
  { provider: "local", name: "local-answering", purpose: "answering", location: "on_premises" },
  { provider: "local", name: "bge-m3", purpose: "embedding", location: "on_premises" },
  { provider: "cloud", name: "cloud-answering", purpose: "answering", location: "cloud" },
  { provider: "cloud", name: "cloud-embedding", purpose: "embedding", location: "cloud" },
];

/** A hub's model settings to seed `state.hubModels` with: those of a new hub, "local only" with the on-premises defaults. */
export function fakeHubModels(overrides: Partial<FakeHubModels> = {}): FakeHubModels {
  return {
    policy: "local_only",
    answering_model: "installation_default",
    embedding_model: { provider: "local", name: "bge-m3" },
    ...overrides,
  };
}

export function createFakeApi(seed: Partial<FakeApiState> = {}): FakeApi {
  const state: FakeApiState = {
    currentUser: null,
    users: [],
    invitations: [],
    invitationTokens: {},
    resetTokens: {},
    passwordResetRequests: [],
    unlockTokens: {},
    unlockLinkRequests: [],
    failedSignIns: {},
    hubs: [],
    pages: [],
    deletions: [],
    deletedPages: {},
    versions: [],
    currentVersions: {},
    neverCurrent: [],
    members: [],
    archivedBy: {},
    attachments: [],
    attachmentVersions: {},
    attachmentBytes: {},
    sessions: [],
    messages: [],
    chatReplies: quotedAnswer([["Hello.", [1], [fakeQuote(1, "Hello, newcomer.")]]]),
    refusedByAddressRateUntil: null,
    refusedByQuestionRateUntil: null,
    questionMaxChars: 2000,
    refusedByDailyTokens: null,
    signInPassword: "password",
    unsafePasswords: [],
    authenticatorCode: "123456",
    authenticatorSecret: "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",
    authenticatorSetUpsBegun: [],
    recoveryCodes: {},
    rememberedBrowsers: {},
    rememberedBrowserDays: 7,
    requirement: "optional",
    restorableDays: RESTORABLE_DAYS,
    questionRecordsKeptDays: 365,
    linkLifetimes: { invitation_hours: 72, reset_link_hours: 1 },
    aiNoticeNotAcknowledgedBy: [],
    indexing: {},
    hurried: 0,
    gapReports: {},
    questionRecords: {},
    providers: [],
    securityEvents: [],
    usage: {
      hubs: [],
      people: [],
      today: { user_daily_tokens: 200000, hub_daily_tokens: 2000000, resets_at: "2026-11-23T00:00:00Z", hubs: [], people: [] },
    },
    setUpSession: false,
    registeredModels: FAKE_REGISTERED_MODELS,
    hubModels: {},
    ...seed,
  };

  const notFound = (what: string) => new ApiError(`${what} not found`, 404);
  /** Throws the API's refusal of a password the rule does not let this person set. */
  function refuseByThePasswordRule(password: string, owner: PasswordOwner): void {
    const requirement = state.unsafePasswords.includes(password) ? "unsafe" : refusedRequirement(password, owner);
    if (requirement) {
      throw new ApiError(PASSWORD_REFUSALS[requirement], 422, undefined, { code: "password_refused", requirement });
    }
  }

  /** The caller, whatever their session: a set-up session included. */
  const requireSignedIn = (): UserPublic => {
    if (!state.currentUser) throw new ApiError("Authentication required", 401);
    return state.currentUser;
  };
  /** The caller. A set-up session is refused: it opens nothing until an authenticator is set up. */
  const requireUser = (): UserPublic => {
    const user = requireSignedIn();
    if (state.setUpSession) {
      throw new ApiError("Set up an authenticator to go on.", 403, undefined, { code: SET_UP_DUE });
    }
    return user;
  };
  /**
   * Opens the user's session in place of the one the browser had, a set-up session where one is due,
   * and answers as sign-in does. `currentUser` and `setUpSession` stand for the browser's session cookie.
   */
  const sessionOf = (user: UserPublic) => {
    state.currentUser = user;
    state.setUpSession = state.requirement === "required" && !user.has_authenticator;
    return { user: whoAmI(user) };
  };
  /** The user as "who am I" shows them: with what their session and the wiki ask of them. */
  const whoAmI = (user: UserPublic): Me => ({
    ...user,
    set_up_due: state.setUpSession,
    two_step_sign_in_required: state.requirement === "required",
    restorable_days: state.restorableDays,
  });
  /** The caller, who must be a system administrator. */
  const requireSystemAdministrator = (): UserPublic => {
    const user = requireUser();
    if (user.role !== "admin") throw new ApiError("Administrator access required", 403);
    return user;
  };
  /** Records a security event of a provider by the caller, as the server does. */
  const recordProviderEvent = (
    type: SecurityEventType,
    by: UserPublic,
    name: string,
    details: SecurityEventPublic["details"] = {}
  ) =>
    state.securityEvents.push({
      occurred_at: new Date().toISOString(),
      type,
      actor: { id: by.id, name: by.full_name || by.email, email: by.email },
      actor_email: null,
      object_type: "provider",
      object_id: name,
      hub: null,
      outcome: "success",
      source_address: "127.0.0.1",
      details,
    });
  const providerNamed = (name: string) =>
    state.providers.find((p) => p.name === name) ?? raise(notFound("Provider"));
  const pendingInvitation = (id: string) =>
    state.invitations.find((i) => i.id === id && i.status === "pending") ??
    raise(new ApiError("This invitation does not exist or is no longer pending", 404));
  const hub = (id: string) => state.hubs.find((h) => h.id === id) ?? raise(notFound("Hub"));
  /** The caller's membership of the hub. The global role gives nothing here, as on the server. */
  const requireMember = (hubId: string): HubMembershipPublic => {
    const user = requireUser();
    hub(hubId);
    return (
      state.members.find((m) => m.hub_id === hubId && m.user_id === user.id) ??
      raise(new ApiError("Hub access required", 403))
    );
  };
  /** Whether the hub is archived. An unknown hub is not. */
  const isArchived = (hubId: string): boolean => state.hubs.some((h) => h.id === hubId && h.archived_at !== null);
  /** The hub's model settings. */
  const modelsOf = (hubId: string): FakeHubModels => (state.hubModels[hubId] ??= fakeHubModels());
  /** Whether the hub is without its embedding model, as the server derives it: the model is no longer registered,
   * or its provider is switched off. */
  const isWithoutEmbeddingModel = (hubId: string): boolean => {
    const { provider, name } = modelsOf(hubId).embedding_model;
    return (
      !state.registeredModels.some((m) => m.provider === provider && m.name === name && m.purpose === "embedding") ||
      state.providers.some((p) => p.name === provider && !p.switched_on)
    );
  };
  /**
   * Refuse a new chat session or a question in an archived hub or a hub without its embedding model, as the server
   * does:
   * membership first, so someone outside the hub is answered as in any hub (`notAMember`), then the archive.
   * shortcut: in a hub that takes questions the fake still takes a question from anyone signed in.
   */
  const requireTakesQuestions = (hubId: string, notAMember: ApiError): void => {
    const refusal = isArchived(hubId)
      ? "Hub is archived"
      : isWithoutEmbeddingModel(hubId)
        ? HUB_WITHOUT_EMBEDDING_MODEL
        : null;
    if (!refusal) return;
    const user = requireUser();
    if (!state.members.some((m) => m.hub_id === hubId && m.user_id === user.id)) throw notAMember;
    throw new ApiError(refusal, 403);
  };
  const requireHubAdministrator = (hubId: string): void => {
    if (requireMember(hubId).role !== "admin") throw new ApiError("Insufficient hub role", 403);
  };
  /** Records the signed-in member's viewing or export of the hub's question records or its gap report. */
  const recordsRead = (
    hubId: string,
    type: "question_records_viewed" | "question_records_exported" | "gap_report_viewed",
    details: Record<string, string | number>
  ): void => {
    const by = requireUser();
    state.securityEvents.push({
      occurred_at: new Date().toISOString(),
      type,
      actor: { id: by.id, name: by.full_name || by.email, email: by.email },
      actor_email: null,
      object_type: null,
      object_id: null,
      hub: { id: hubId, name: hub(hubId).name },
      outcome: "success",
      source_address: "127.0.0.1",
      details,
    });
  };
  /** Whether the page is deleted: out of view, as a page that does not exist. */
  const isDeleted = (p: PagePublic): boolean => p.id in state.deletedPages;
  const page = (hubId: string, id: string) =>
    state.pages.find((p) => p.hub_id === hubId && p.id === id && !isDeleted(p)) ?? raise(notFound("Page"));
  /** The attachment of the page, for a current member of the hub, archived or not, as the server finds it. */
  const attachmentToRead = (hubId: string, pageId: string, attachmentId: string): AttachmentPublic => {
    requireMember(hubId);
    page(hubId, pageId);
    return (
      state.attachments.find((a) => a.id === attachmentId && a.page_id === pageId) ?? raise(notFound("Attachment"))
    );
  };
  // An attachment seeded without versions is given its one version, with an id of its own, when first read.
  const versionsOf = (attachment: AttachmentPublic): AttachmentVersionPublic[] =>
    (state.attachmentVersions[attachment.id] ??= [
      {
        id: nextId("attachment-version"),
        version_number: 1,
        file_size: attachment.file_size,
        uploaded_by_name: null,
        created_at: attachment.created_at,
        is_current: true,
      },
    ]);
  /** Whether the attachment version has been current: none that waits, failed, is held, was rejected or skipped. */
  const hasBeenCurrent = (v: AttachmentVersionPublic): boolean =>
    !["queued", "indexing", "failed", "held", "rejected", "skipped"].includes(v.index_status?.state ?? "done");
  /** The attachment as a viewer is served it: no index status, and counting the versions that have been current. */
  const asCurrentAttachment = (attachment: AttachmentPublic): AttachmentPublic => ({
    ...withoutIndexStatus(attachment),
    version_count: versionsOf(attachment).filter(hasBeenCurrent).length,
  });
  /** The attachment's newest version (`newestOf`), or its last while each was rejected. */
  const newestVersionOf = (attachment: AttachmentPublic): AttachmentVersionPublic =>
    newestOf(versionsOf(attachment)) ?? versionsOf(attachment)[0];
  /**
   * The attachment as editors and hub administrators are served it: with the index status of its newest version, when
   * the fake knows it: a seeded version has none, unless its type gives no passages.
   */
  const attachmentWithIndexStatus = (attachment: AttachmentPublic): AttachmentPublic => {
    const newest = newestVersionOf(attachment);
    const status =
      newest.index_status ??
      (attachment.is_searchable
        ? null
        : indexStatus("not_searchable", { version_id: newest.id, saved_at: attachment.created_at }));
    return status ? { ...attachment, index_status: status } : attachment;
  };
  /**
   * Refuse trying a version again unless its indexing failed and it is the newest of its page or attachment, as the
   * server does; then it waits for the worker again.
   */
  const tryAgain = (version: { index_status?: IndexStatusPublic | null }, isNewest: boolean): IndexStatusPublic => {
    if (version.index_status?.state !== "failed") {
      throw new ApiError("Only a version whose indexing failed can be tried again.", 409);
    }
    if (!isNewest) {
      throw new ApiError("A newer version has been saved since. Only the newest version can be tried again.", 409);
    }
    version.index_status = indexStatus("queued", version.index_status);
    return version.index_status;
  };
  /** Refuse a parent that is not a page of the hub in view, deleted or missing, as the server does. */
  const requireParent = (hubId: string, parentId: string): void => {
    if (!state.pages.some((p) => p.hub_id === hubId && p.id === parentId && !isDeleted(p))) {
      throw new ApiError("Parent page not found in this hub", 404);
    }
  };
  /** Whether the caller is a viewer of the hub. shortcut: a caller who is no member of it reads as an editor. */
  const isViewer = (hubId: string): boolean =>
    state.members.some((m) => m.hub_id === hubId && m.user_id === state.currentUser?.id && m.role === "viewer");
  /** Whether a viewer is served the page: it has a current version. */
  const isShownToViewers = (p: PagePublic): boolean => state.currentVersions[p.id] !== null;
  /** The page as a viewer is served it: at its current version, at the top of the hub while its parent has none. */
  const asCurrent = (p: PagePublic): PagePublic => {
    const current = state.currentVersions[p.id];
    const parent = state.pages.find((q) => q.id === p.parent_id);
    return {
      ...p,
      content: current?.content ?? p.content,
      updated_at: current?.updated_at ?? p.updated_at,
      updated_by_id: current ? current.updated_by_id ?? null : p.updated_by_id,
      updated_by: current ? current.updated_by ?? null : p.updated_by,
      attachments: p.attachments.map(asCurrentAttachment),
      latest_version_number: current?.version_number ?? p.latest_version_number,
      current_version_number: current?.version_number ?? p.latest_version_number,
      parent_id: parent && isShownToViewers(parent) ? p.parent_id : null,
    };
  };
  /**
   * The page as editors and hub administrators are served it: with the index status of its newest version, when the
   * fake knows it (a seeded version has none), and the rejection of its last version if a hub administrator rejected it.
   */
  const withIndexStatus = (p: PagePublic): PagePublic => {
    const versions = state.versions.filter((v) => v.page_id === p.id);
    const newest = versions.find((v) => v.version_number === p.latest_version_number);
    const last = versions.reduce<PageVersionPublic | undefined>(
      (found, v) => (found && found.version_number > v.version_number ? found : v),
      undefined
    );
    const served = newest?.index_status ? { ...p, index_status: newest.index_status } : p;
    return last?.index_status?.state === "rejected"
      ? { ...served, rejection: { version_number: last.version_number, note: last.index_status.note } }
      : served;
  };
  /** The page as the caller is served it: a viewer at its current version, anyone else at its newest. */
  const pageFor = (hubId: string, id: string): PagePublic => {
    const p = page(hubId, id);
    if (!isViewer(hubId)) return withIndexStatus(p);
    return isShownToViewers(p) ? asCurrent(p) : raise(notFound("Page"));
  };
  /** Make `content` the page's text, as its newest version by `author`; the version it had stays current until `makeCurrent`. */
  const appendVersion = (p: PagePublic, author: UserPublic, content: string): void => {
    if (!(p.id in state.currentVersions)) {
      const { latest_version_number, updated_at, updated_by_id, updated_by } = p;
      state.currentVersions[p.id] = {
        version_number: latest_version_number ?? 0,
        content: p.content,
        updated_at,
        updated_by_id,
        updated_by,
      };
    }
    Object.assign(p, { content, updated_at: now(), updated_by_id: author.id, updated_by: briefOf(author) });
    const pageVersions = state.versions.filter((v) => v.page_id === p.id);
    const number = Math.max(p.latest_version_number ?? 0, ...pageVersions.map((v) => v.version_number)) + 1;
    pageVersions.forEach((v) => (v.is_latest = false));
    const version = fakeVersion({
      page_id: p.id,
      version_number: number,
      title: p.title,
      content: p.content,
      created_by_id: author.id,
      created_by: briefOf(author),
      is_latest: true,
    });
    version.index_status = indexStatus("queued", { version_id: version.id, saved_at: version.created_at });
    state.versions.push(version);
    state.neverCurrent.push(version.id);
    p.latest_version_number = number;
    p.current_version_number = state.currentVersions[p.id]?.version_number ?? null;
  };
  /** The page's id and the ids of every page below it, deleted or not. */
  const withPagesUnder = (pageId: string): string[] => [pageId, ...pagesUnder(state.pages, pageId)];
  /** The page and every page under it it would bring back: those of its deletion, reached through them. */
  const comesBackWith = (pageId: string): string[] => [
    pageId,
    ...pagesUnder(state.pages, pageId, (p) => state.deletedPages[p.id] === state.deletedPages[pageId]),
  ];
  const deletionOf = (p: PagePublic): FakeDeletion => state.deletions.find((d) => d.id === state.deletedPages[p.id])!;
  /** The pages above the deleted page that are of its deletion, nearest first; the last is the page that was deleted. */
  const aboveInItsDeletion = (p: PagePublic): PagePublic[] => {
    const above: PagePublic[] = [];
    for (let parent = state.pages.find((q) => q.id === p.parent_id); parent; ) {
      if (state.deletedPages[parent.id] !== state.deletedPages[p.id] || above.includes(parent)) break;
      above.push(parent);
      const grandparentId = parent.parent_id;
      parent = state.pages.find((q) => q.id === grandparentId);
    }
    return above;
  };
  /**
   * Whether the member, with the hub role they have now, may list and restore the deleted page, as the server decides:
   * a hub administrator any; an editor a page they created, unless a hub administrator deleted it.
   */
  const mayRestore = (membership: HubMembershipPublic, p: PagePublic): boolean =>
    membership.role === "admin" ||
    (membership.role === "editor" && p.created_by_id === membership.user_id && !deletionOf(p).by_hub_administrator);
  /** The hub's deleted pages that can still be restored and that the member may restore. */
  const restorable = (hubId: string, membership: HubMembershipPublic): PagePublic[] =>
    state.pages.filter(
      (p) =>
        p.hub_id === hubId &&
        isDeleted(p) &&
        Date.parse(deletionOf(p).restorable_until) > Date.now() &&
        mayRestore(membership, p)
    );
  const entryOf = (p: PagePublic): DeletedPagePublic => {
    const deletion = deletionOf(p);
    const above = aboveInItsDeletion(p);
    return {
      id: p.id,
      title: p.title,
      pages_under: comesBackWith(p.id).length - 1,
      deleted_by: deletion.deleted_by,
      deleted_at: deletion.deleted_at,
      restorable_until: deletion.restorable_until,
      parent_is_deleted: p.parent_id !== null && p.parent_id in state.deletedPages,
      deleted_with: above.at(-1)?.title ?? null,
    };
  };
  /**
   * The hub's deleted pages as the server lists them to the member, most recently deleted first: one entry per top
   * of what they may restore inside each deletion, a page with no page above it in its deletion they may restore.
   */
  const deletedEntries = (hubId: string, membership: HubMembershipPublic): DeletedPagePublic[] =>
    restorable(hubId, membership)
      .filter((p) => !aboveInItsDeletion(p).some((above) => mayRestore(membership, above)))
      .map(entryOf)
      .sort((a, b) => Date.parse(b.deleted_at) - Date.parse(a.deleted_at));
  /**
   * Erase for good every deleted page whose time to be restored has passed, as the server does in passing whenever a
   * page is deleted and whenever the deleted pages are listed: a page under one that is not erased with it stands at
   * the top of its hub, still deleted.
   */
  const erasePastTheirTime = (): void => {
    const past = new Set(state.deletions.filter((d) => Date.parse(d.restorable_until) <= Date.now()).map((d) => d.id));
    const erased = new Set(Object.keys(state.deletedPages).filter((id) => past.has(state.deletedPages[id])));
    for (const p of state.pages) {
      if (p.parent_id !== null && erased.has(p.parent_id) && !erased.has(p.id)) p.parent_id = null;
    }
    state.pages = state.pages.filter((p) => !erased.has(p.id));
    state.versions = state.versions.filter((v) => !erased.has(v.page_id));
    // Their attachments go with every version and its bytes.
    for (const gone of state.attachments.filter((a) => erased.has(a.page_id))) {
      for (const { version_number } of versionsOf(gone)) {
        delete state.attachmentBytes[attachmentBytesKey(gone.id, version_number)];
      }
      delete state.attachmentVersions[gone.id];
    }
    state.attachments = state.attachments.filter((a) => !erased.has(a.page_id));
    for (const id of erased) delete state.deletedPages[id];
    state.deletions = state.deletions.filter((d) => !past.has(d.id));
  };
  /** The deleted page as the server reads it to the member: with the tree of the pages that would come back with it. */
  const readOf = (p: PagePublic, membership: HubMembershipPublic): DeletedPageRead => {
    const childPagesOf = (above: PagePublic): DeletedPageInTree[] =>
      state.pages
        .filter((c) => c.parent_id === above.id && state.deletedPages[c.id] === state.deletedPages[above.id])
        .sort((a, b) => a.title.localeCompare(b.title))
        .map((c) => ({ id: c.id, title: c.title, may_restore: mayRestore(membership, c), child_pages: childPagesOf(c) }));
    return { ...entryOf(p), content: p.content, attachments: [...p.attachments], child_pages: childPagesOf(p) };
  };
  /**
   * Refuse restoring a version in an archived hub, as the server does: the hub role first, so someone who may not
   * change pages anyway is answered as in any hub, then "Hub is read-only". Creating, saving, moving and deleting a
   * page, and uploading and deleting an attachment, ask `requireToChange` instead.
   * shortcut: in a hub that is not archived the fake still takes a restored version from anyone signed in.
   */
  const requireChangeable = (hubId: string): void => {
    if (isArchived(hubId)) requireToChange(hubId);
  };
  /**
   * Refuse a change of a page or an attachment as the server does (`require_to_change`): membership, then a hub
   * role that changes pages and attachments, then a hub that is not archived. Returns the caller's membership.
   */
  const requireToChange = (hubId: string): HubMembershipPublic => {
    const membership = requireMember(hubId);
    if (membership.role === "viewer") throw new ApiError("Insufficient hub role", 403);
    if (isArchived(hubId)) throw new ApiError("Hub is read-only", 403);
    return membership;
  };
  /**
   * Refuse moving or deleting the page as the server does (docs/adr/0012): after `requireToChange` and finding the
   * page, a hub administrator may, for any page, and an editor for a page they created. Returns the page and the
   * caller's membership.
   */
  const requireToDisposeOf = (hubId: string, pageId: string): { target: PagePublic; membership: HubMembershipPublic } => {
    const membership = requireToChange(hubId);
    const target = page(hubId, pageId);
    if (membership.role !== "admin" && target.created_by_id !== membership.user_id) {
      throw new ApiError("Only the page's creator or a hub administrator may move or delete it", 403);
    }
    return { target, membership };
  };
  /** The bytes of one version of the attachment; one seeded without any downloads as the attachment's name. */
  const bytesOf = (attachment: AttachmentPublic, versionNumber: number): Blob =>
    state.attachmentBytes[attachmentBytesKey(attachment.id, versionNumber)] ??
    new Blob([attachment.filename], { type: attachment.content_type });

  /** Whether the hub has a hub administrator who is not deactivated, optionally one besides `otherThan`. */
  const hasActiveHubAdministrator = (hubId: string, otherThan?: string) =>
    state.members.some(
      (m) =>
        m.hub_id === hubId &&
        m.role === "admin" &&
        m.user_id !== otherThan &&
        state.users.some((u) => u.id === m.user_id && u.is_active)
    );
  /** Every hub in the order of the hub directory, as the server orders it: by name, then by id. */
  const inDirectoryOrder = (): HubPublic[] =>
    [...state.hubs].sort((a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
  /** The hub as the hub directory shows it. */
  const directoryEntry = (h: HubPublic): HubDirectoryEntry => {
    const archivedBy = state.users.find((u) => u.id === state.archivedBy[h.id]);
    return {
      id: h.id,
      name: h.name,
      description: h.description,
      has_active_hub_administrator: hasActiveHubAdministrator(h.id),
      archived_at: h.archived_at,
      archived_by_name: archivedBy ? displayName(archivedBy) : null,
      policy: modelsOf(h.id).policy,
      embedding_model: { ...modelsOf(h.id).embedding_model },
    };
  };
  /** The user about to be named hub administrator: known and not deactivated. */
  const userToNameHubAdministrator = (userId: string): UserPublic => {
    const named = state.users.find((u) => u.id === userId) ?? raise(notFound("User"));
    if (!named.is_active) throw new ApiError("A deactivated user cannot be named hub administrator.", 400);
    return named;
  };
  /** The user a hub administrator adds by exact email address, compared as signing in compares it on the server. */
  const userToAddByEmail = (email: string): UserPublic => {
    const found =
      state.users.find((u) => u.email === email.toLowerCase()) ??
      raise(new ApiError("No user has this email address.", 404));
    return notDeactivated(found);
  };
  /** The user a hub administrator gives a hub role by user id. */
  const userToAdd = (userId: string): UserPublic =>
    notDeactivated(state.users.find((u) => u.id === userId) ?? raise(notFound("User")));
  const notDeactivated = (user: UserPublic): UserPublic => {
    if (!user.is_active) throw new ApiError("A deactivated user cannot be added to a hub.", 400);
    return user;
  };
  /** A membership as the list of members carries it: with the member's name and email address. */
  const member = (membership: HubMembershipPublic): HubMemberPublic => {
    const user = state.users.find((u) => u.id === membership.user_id) ?? raise(notFound("User"));
    return { ...membership, email: user.email, full_name: user.full_name };
  };
  /**
   * Make the user a member with this hub role, or change the hub role they have.
   * Refused when it would take the role from the hub's last active hub administrator.
   */
  const setHubRole = (hubId: string, userId: string, role: HubRole): HubMembershipPublic => {
    const existing = state.members.find((m) => m.hub_id === hubId && m.user_id === userId);
    if (existing) {
      if (existing.role === "admin" && role !== "admin" && !hasActiveHubAdministrator(hubId, userId)) {
        throw new ApiError(LAST_ACTIVE_HUB_ADMINISTRATOR, 400);
      }
      existing.role = role;
      existing.granted_by = requireSignedIn().id;
      existing.updated_at = now();
      return existing;
    }
    const created: HubMembershipPublic = {
      ...fakeMembership(hubId, userId, role),
      granted_by: requireSignedIn().id,
    };
    state.members.push(created);
    return created;
  };
  /**
   * End the user's membership of the hub; nothing else of theirs is touched.
   * Refused for the hub's last active hub administrator; a deactivated one can always be removed.
   */
  const removeMember = (hubId: string, userId: string): void => {
    const existing =
      state.members.find((m) => m.hub_id === hubId && m.user_id === userId) ?? raise(notFound("Member"));
    const isActive = state.users.some((u) => u.id === userId && u.is_active);
    if (existing.role === "admin" && isActive && !hasActiveHubAdministrator(hubId, userId)) {
      throw new ApiError(LAST_ACTIVE_HUB_ADMINISTRATOR, 400);
    }
    state.members.splice(state.members.indexOf(existing), 1);
  };
  // As the backend does: five failed sign-ins in a row inside 15 minutes close the address for 15 minutes.
  /** Throws the lockout answer while the lowercased address is locked out. */
  function refuseDuringALockout(address: string): void {
    const lockedUntil = state.failedSignIns[address]?.lockedUntil;
    if (lockedUntil && lockedUntil > Date.now()) {
      throw new ApiError(
        `Too many sign-in attempts. Please try again in ${LOCKOUT_LENGTH_MS / 60_000} minutes, or get an email with a link to sign in sooner.`,
        429,
        undefined,
        { code: LOCKOUT }
      );
    }
  }
  /** Counts a failed sign-in for the lowercased address. Call it only when the address is not locked out. */
  function recordFailedSignIn(address: string): void {
    const at = Date.now();
    let record = state.failedSignIns[address];
    // A record whose window is over counts for nothing; so does one whose lockout is over.
    if (!record || record.firstFailedAt <= at - FAILED_SIGN_IN_WINDOW_MS) {
      record = { failures: 0, firstFailedAt: at, lockedUntil: null };
    }
    record.failures += 1;
    if (record.failures >= FAILED_SIGN_INS_FOR_A_LOCKOUT) record.lockedUntil = at + LOCKOUT_LENGTH_MS;
    state.failedSignIns[address] = record;
  }

  const wrongCode = (status: number) =>
    new ApiError("That code is not correct.", status, undefined, { code: "wrong_code" });
  /** The caller, proving something about themselves: refused during a lockout of their address, which is returned. */
  const requireUserNotLockedOut = (signedIn = requireUser): { user: UserPublic; address: string } => {
    const user = signedIn();
    const address = user.email.toLowerCase();
    refuseDuringALockout(address);
    return { user, address };
  };
  /** The caller, having proved their password; a wrong one is a failed sign-in. */
  const requireUserProvingPassword = (password: string): { user: UserPublic; address: string } => {
    const proving = requireUserNotLockedOut();
    if (password !== state.signInPassword) {
      recordFailedSignIn(proving.address);
      throw new ApiError("The current password is not correct", 400, undefined, {
        code: "wrong_current_password",
      });
    }
    return proving;
  };
  /** The caller, having proved their password and a code from their authenticator; a wrong one is a failed sign-in. */
  const requireUserProving = (password: string, code: string): UserPublic => {
    const { user, address } = requireUserProvingPassword(password);
    if (!user.has_authenticator) {
      throw new ApiError("No authenticator is set up.", 409, undefined, { code: "no_authenticator" });
    }
    if (code !== state.authenticatorCode) {
      recordFailedSignIn(address);
      throw wrongCode(400);
    }
    return user;
  };
  const authenticatorSetUpOf = (user: UserPublic): AuthenticatorSetUp => {
    const secret = state.authenticatorSecret;
    const account = encodeURIComponent(`Wiki:${user.email}`);
    return { secret, otpauth_uri: `otpauth://totp/${account}?secret=${secret}&issuer=Course%20Work%20Wiki` };
  };
  // As the backend does: letter case and separators, as typed, do not matter.
  const asStored = (recoveryCode: string) => recoveryCode.toUpperCase().replace(/[^A-Z0-9]/g, "");
  let recoveryCodeSets = 0;
  /** Gives the user a new set of ten recovery codes, voiding the set they had. */
  const issueRecoveryCodes = (user: UserPublic): string[] => {
    const set = String(++recoveryCodeSets).padStart(4, "0");
    const codes = Array.from({ length: 10 }, (_, i) => `FAKE-${set}-CODE-${String(i).padStart(4, "0")}`);
    state.recoveryCodes[user.id] = [...codes];
    return codes;
  };

  /** Removes the user's authenticator with all that hangs on it: a move begun, the recovery codes, the remembered browsers. */
  const removeAuthenticatorOf = (user: UserPublic): void => {
    state.authenticatorSetUpsBegun = state.authenticatorSetUpsBegun.filter((id) => id !== user.id);
    user.has_authenticator = false;
    delete state.recoveryCodes[user.id];
    delete state.rememberedBrowsers[user.id];
  };

  /**
   * The failures a hub administrator took off the "needs attention" list. Trying a version again gives it a new index
   * status, so a version that fails again is on the list again.
   */
  const takenOffTheList = new WeakSet<IndexStatusPublic>();
  /**
   * The hub's "needs attention" list as the server builds it: failed and held newest versions of pages that are not
   * deleted.
   */
  const needsAttentionOf = (hubId: string): NeedsAttentionEntry[] => {
    const entries: NeedsAttentionEntry[] = [];
    const isOnTheList = (status?: IndexStatusPublic | null): status is IndexStatusPublic & { state: "failed" | "held" } =>
      (status?.state === "failed" && !takenOffTheList.has(status)) || status?.state === "held";
    const listed = (status: IndexStatusPublic & { state: "failed" | "held" }) => ({
      saved_at: status.saved_at,
      state: status.state,
      reason: status.state === "failed" ? status.reason ?? "" : null,
      fragments: status.state === "held" ? status.fragments : [],
    });
    for (const p of state.pages.filter((p) => p.hub_id === hubId && !isDeleted(p))) {
      const of = { page_id: p.id, page_title: p.title };
      const newest = state.versions.find((v) => v.page_id === p.id && v.version_number === p.latest_version_number);
      if (newest && isOnTheList(newest.index_status)) {
        entries.push({
          ...of,
          attachment_id: null,
          attachment_name: null,
          version_id: newest.id,
          version_number: newest.version_number,
          saved_by: newest.created_by,
          ...listed(newest.index_status),
        });
      }
      for (const attachment of state.attachments.filter((a) => a.page_id === p.id)) {
        const version = newestVersionOf(attachment);
        if (!isOnTheList(version.index_status)) continue;
        // shortcut: an attachment version names its uploader only by name, so the fake finds the user by it.
        const uploader = [...state.users, state.currentUser].find((u) => u && displayName(u) === version.uploaded_by_name);
        entries.push({
          ...of,
          attachment_id: attachment.id,
          attachment_name: attachment.filename,
          version_id: version.id,
          version_number: version.version_number,
          saved_by: uploader ? briefOf(uploader) : null,
          ...listed(version.index_status),
        });
      }
    }
    return entries.sort((a, b) => b.saved_at.localeCompare(a.saved_at));
  };
  /**
   * The entry of the list that names the version as `listedAs`, and the version, after the hub role and a hub that is
   * not archived, as the server checks them.
   */
  const onTheList = (hubId: string, versionId: string, listedAs: "failed" | "held") => {
    requireHubAdministrator(hubId);
    if (isArchived(hubId)) throw new ApiError("Hub is read-only", 403);
    const entry = needsAttentionOf(hubId).find((e) => e.version_id === versionId && e.state === listedAs);
    if (!entry) throw new ApiError("This version is not on the list.", 404);
    const version: { index_status?: IndexStatusPublic | null } =
      entry.attachment_id === null
        ? state.versions.find((v) => v.id === versionId)!
        : newestVersionOf(state.attachments.find((a) => a.id === entry.attachment_id)!);
    return { entry, version, status: version.index_status! };
  };
  /**
   * Withdraw the rejected page version: the page's newest version is the last one not rejected, and editors edit from
   * it; that version, if any.
   */
  const withdraw = (pageId: string): PageVersionPublic | undefined => {
    const p = state.pages.find((q) => q.id === pageId)!;
    const versions = state.versions.filter((v) => v.page_id === pageId);
    const newest = newestOf(versions);
    versions.forEach((v) => (v.is_latest = v === newest));
    p.content = newest?.content ?? "";
    p.latest_version_number = newest?.version_number ?? 0;
    if (state.currentVersions[pageId]?.version_number === p.latest_version_number) {
      delete state.currentVersions[pageId];
      p.current_version_number = p.latest_version_number;
    }
    return newest;
  };
  /**
   * After a rejection, the newest version waits for the worker again, as the server writes work for it, unless it is
   * current, held or waiting already.
   */
  const queueIfLeft = (
    newest: { id: string; index_status?: IndexStatusPublic | null; created_at: string } | undefined,
    isCurrent: boolean
  ): void => {
    if (!newest || isCurrent || isWaiting(newest.index_status) || newest.index_status?.state === "held") return;
    newest.index_status = indexStatus(
      "queued",
      newest.index_status ?? { version_id: newest.id, saved_at: newest.created_at }
    );
  };

  /** The registered model of the purpose that a hub's choice names. */
  const registered = (choice: ModelChoice, purpose: RegisteredModel["purpose"]): RegisteredModel | undefined =>
    state.registeredModels.find((m) => m.provider === choice.provider && m.name === choice.name && m.purpose === purpose);
  const isSwitchedOff = (provider: string): boolean =>
    state.providers.some((p) => p.name === provider && !p.switched_on);
  /** The server's rule: a model is permitted while its provider is switched on and on-premises or the policy says any. */
  const isPermitted = (policy: HubModels["policy"], model: RegisteredModel): boolean =>
    !isSwitchedOff(model.provider) && (model.location === "on_premises" || policy === "any_configured_provider");
  /** The choice, when the hub may choose it for the purpose under the policy; the server's refusal otherwise. */
  const permittedChoice = (
    policy: HubModels["policy"],
    choice: ModelChoice,
    purpose: RegisteredModel["purpose"]
  ): ModelChoice => {
    const named = `"${choice.name}" of provider "${choice.provider}"`;
    const model = registered(choice, purpose) ?? raise(new ApiError(`${named} is not a registered ${purpose} model`, 400));
    if (isSwitchedOff(model.provider)) {
      throw new ApiError(`${named} is not permitted: its provider is switched off`, 400);
    }
    if (!isPermitted(policy, model)) throw new ApiError(`${named} is not permitted by the hub's model policy`, 400);
    return { provider: model.provider, name: model.name };
  };
  /** The installation's default of the purpose: its first on-premises model. */
  const defaultOf = (purpose: RegisteredModel["purpose"]): ModelChoice => {
    const { provider, name } = state.registeredModels.find((m) => m.purpose === purpose && m.location === "on_premises")!;
    return { provider, name };
  };
  /** The answering model the hub's settings name: the installation's default while it follows the default. */
  const answeringOf = (models: FakeHubModels): ModelChoice =>
    models.answering_model === "installation_default" ? defaultOf("answering") : models.answering_model;
  /** The hub's model settings as its hub administrators read them. */
  const hubModelsOf = (hubId: string): HubModels => ({
    ...structuredClone(modelsOf(hubId)),
    answering_model: {
      ...answeringOf(modelsOf(hubId)),
      installation_default: modelsOf(hubId).answering_model === "installation_default",
    },
    default_answering_model: defaultOf("answering"),
    models: state.registeredModels.filter((m) => m.purpose === "answering" && isPermitted(modelsOf(hubId).policy, m)),
  });

  let browsersRemembered = 0;
  const settings = () => ({
    requirement: state.requirement,
    remembered_browser_days: state.rememberedBrowserDays,
  });

  const api: FakeApi = {
    state,
    makeCurrent: () => {
      for (const p of state.pages) {
        if (!(p.id in state.currentVersions)) continue;
        const versions = state.versions.filter((v) => v.page_id === p.id);
        const newest = versions.find((v) => v.version_number === p.latest_version_number);
        if (newest?.index_status?.state === "failed" || newest?.index_status?.state === "held") continue;
        for (const v of versions) {
          if (v !== newest && isWaiting(v.index_status)) v.index_status = { ...v.index_status!, state: "skipped" };
        }
        if (newest?.index_status) newest.index_status = indexStatus("done", newest.index_status);
        state.neverCurrent = state.neverCurrent.filter((id) => id !== newest?.id);
        p.current_version_number = p.latest_version_number;
        delete state.currentVersions[p.id];
      }
      for (const attachment of state.attachments) {
        const newest = newestVersionOf(attachment);
        const earlier = versionsOf(attachment).filter((v) => v !== newest);
        if (!isWaiting(newest.index_status)) continue;
        newest.index_status = indexStatus("done", newest.index_status!);
        newest.is_current = true;
        for (const v of earlier) {
          v.is_current = false;
          if (isWaiting(v.index_status)) v.index_status = { ...v.index_status!, state: "skipped" };
        }
        const current = { current_version_number: newest.version_number, file_size: newest.file_size };
        Object.assign(attachment, current);
        // The page's attachment references show it from now on.
        const onPage = state.pages.find((p) => p.id === attachment.page_id);
        if (onPage && !onPage.attachments.some((a) => a.id === attachment.id)) onPage.attachments.push(attachment);
        for (const entry of onPage?.attachments.filter((a) => a.id === attachment.id) ?? []) Object.assign(entry, current);
      }
    },
    auth: {
      signIn: async ({ email, password, code, remember_browser, remembered_browser_token }) => {
        const address = email.toLowerCase();
        refuseDuringALockout(address);
        const user = state.users.find((u) => u.email.toLowerCase() === address);
        const passwordIsRight = password === state.signInPassword;
        if (!user || !passwordIsRight || !user.is_active) {
          recordFailedSignIn(address);
          if (user && passwordIsRight) throw new ApiError("User is disabled", 403);
          throw new ApiError("Incorrect email or password", 401);
        }
        let recoveryCodesLeft: number | undefined;
        let rememberedBrowserToken: string | undefined;
        const remembering = state.rememberedBrowserDays !== null;
        const remembered =
          remembering && (state.rememberedBrowsers[user.id] ?? []).includes(remembered_browser_token ?? "");
        // A remembered browser is spared the code, never the password.
        if (user.has_authenticator && !remembered) {
          // Neither a failed sign-in nor a successful one: the count stays as it is.
          if (!code) {
            throw new ApiError("Enter the code from your authenticator.", 401, undefined, {
              code: CODE_NEEDED,
              rememberedBrowserDays: state.rememberedBrowserDays,
            });
          }
          if (code !== state.authenticatorCode) {
            // A recovery code is taken in its place, once.
            const left = (state.recoveryCodes[user.id] ?? []).filter((c) => asStored(c) !== asStored(code));
            if (left.length === (state.recoveryCodes[user.id] ?? []).length) {
              recordFailedSignIn(address);
              throw wrongCode(401);
            }
            state.recoveryCodes[user.id] = left;
            recoveryCodesLeft = left.length;
          } else if (remember_browser && remembering) {
            // Only after a code from the authenticator: a recovery code remembers nothing.
            rememberedBrowserToken = `fake-browser-token-${++browsersRemembered}`;
            (state.rememberedBrowsers[user.id] ??= []).push(rememberedBrowserToken);
          }
        }
        delete state.failedSignIns[address];
        return { ...sessionOf(user), recoveryCodesLeft, rememberedBrowserToken };
      },
      me: async () => whoAmI(requireSignedIn()),
      // Works without a session too.
      signOut: async () => {
        state.currentUser = null;
        state.setUpSession = false;
      },
      changePassword: async ({ current_password, new_password }) => {
        const user = requireUser();
        // A wrong current password counts as a failed sign-in for the user's address.
        const address = user.email.toLowerCase();
        refuseDuringALockout(address);
        if (current_password !== state.signInPassword) {
          recordFailedSignIn(address);
          throw new ApiError("The current password is not correct", 400, undefined, {
            code: "wrong_current_password",
          });
        }
        refuseByThePasswordRule(new_password, { email: user.email, name: user.full_name });
        state.signInPassword = new_password;
        delete state.failedSignIns[address];
        delete state.rememberedBrowsers[user.id];
      },
      beginAuthenticatorSetUp: async (password) => {
        const { user, address } = requireUserNotLockedOut(requireSignedIn);
        // A set-up session is not asked: it was opened with the password a moment ago.
        if (!state.setUpSession && password !== state.signInPassword) {
          recordFailedSignIn(address);
          throw new ApiError("The current password is not correct", 400, undefined, {
            code: "wrong_current_password",
          });
        }
        if (user.has_authenticator) {
          throw new ApiError("An authenticator is already set up.", 409, undefined, { code: "set_up_refused" });
        }
        if (!state.authenticatorSetUpsBegun.includes(user.id)) state.authenticatorSetUpsBegun.push(user.id);
        return authenticatorSetUpOf(user);
      },
      completeAuthenticatorSetUp: async (code) => {
        const { user, address } = requireUserNotLockedOut(requireSignedIn);
        if (!state.authenticatorSetUpsBegun.includes(user.id)) {
          throw new ApiError("Begin setting up an authenticator first.", 409, undefined, {
            code: "set_up_refused",
          });
        }
        if (code !== state.authenticatorCode) {
          recordFailedSignIn(address);
          throw wrongCode(400);
        }
        state.authenticatorSetUpsBegun = state.authenticatorSetUpsBegun.filter((id) => id !== user.id);
        user.has_authenticator = true;
        // After a move, as the backend does.
        delete state.rememberedBrowsers[user.id];
        const recoveryCodes = issueRecoveryCodes(user);
        // A set-up session is replaced by the ordinary session: what it was opened for is done.
        if (state.setUpSession) sessionOf(user);
        return { recoveryCodes };
      },
      newRecoveryCodes: async ({ password, code }) => issueRecoveryCodes(requireUserProving(password, code)),
      beginAuthenticatorMove: async ({ password, code }) => {
        const user = requireUserProving(password, code);
        // What the user has stays until the first code from the new device, as in set-up.
        if (!state.authenticatorSetUpsBegun.includes(user.id)) state.authenticatorSetUpsBegun.push(user.id);
        return authenticatorSetUpOf(user);
      },
      turnOffAuthenticator: async ({ password, code }) => {
        requireUserProvingPassword(password);
        if (state.requirement === "required") {
          throw new ApiError(
            "Two-step sign-in is required of everyone, so an authenticator cannot be turned off.",
            409,
            undefined,
            { code: "two_step_sign_in_required" }
          );
        }
        removeAuthenticatorOf(requireUserProving(password, code));
      },
      forgetRememberedBrowsers: async () => {
        delete state.rememberedBrowsers[requireUser().id];
      },
      // No session is needed, and the answer says nothing about the address.
      requestPasswordReset: async (email) => {
        state.passwordResetRequests.push(email);
      },
      // No session is needed, and the answer says nothing about the address.
      requestUnlockLink: async (email) => {
        state.unlockLinkRequests.push(email);
      },
      // No session is needed, and none is given.
      unlock: async (token) => {
        const user = state.users.find((u) => u.id === state.unlockTokens[token]);
        if (!user || !user.is_active) {
          // As the backend does: one answer, whatever made the link unusable.
          throw new ApiError("This link is no longer valid.", 410);
        }
        delete state.unlockTokens[token];
        delete state.failedSignIns[user.email.toLowerCase()];
      },
      // No session is needed, and none is given.
      resetPassword: async ({ token, password }) => {
        const user = state.users.find((u) => u.id === state.resetTokens[token]);
        if (!user || !user.is_active) {
          // As the backend does: one answer, whatever made the link unusable.
          throw new ApiError("This reset link is no longer valid. Ask for a new one", 410);
        }
        // A refusal by the password rule leaves the link usable.
        refuseByThePasswordRule(password, { email: user.email, name: user.full_name });
        delete state.resetTokens[token];
        // As the backend does: a lockout of the user's address ends, with its count.
        delete state.failedSignIns[user.email.toLowerCase()];
        delete state.rememberedBrowsers[user.id];
        state.signInPassword = password;
        // As the backend does: every session of the user ends, this browser's among them.
        if (state.currentUser?.id === user.id) {
          state.currentUser = null;
          state.setUpSession = false;
        }
      },
    },
    hubs: {
      list: async () => {
        const user = requireUser();
        return state.hubs.filter((h) => state.members.some((m) => m.hub_id === h.id && m.user_id === user.id));
      },
      get: async (hubId): Promise<HubRead> => (
        requireUser(),
        { ...hub(hubId), without_embedding_model: isWithoutEmbeddingModel(hubId), policy: modelsOf(hubId).policy }
      ),
      create: async (payload) => {
        requireSystemAdministrator();
        const named = userToNameHubAdministrator(payload.hub_administrator_id);
        // Set once, as the server does: nothing changes them afterwards.
        const policy = payload.policy ?? "local_only";
        const embedding = permittedChoice(policy, payload.embedding_model ?? defaultOf("embedding"), "embedding");
        const created = fakeHub({ name: payload.name, description: payload.description ?? null });
        state.hubs.push(created);
        state.hubModels[created.id] = fakeHubModels({ policy, embedding_model: embedding });
        // The named user is the hub's only member; the creator is one only by naming themselves.
        setHubRole(created.id, named.id, "admin");
        return created;
      },
      myRole: async (hubId): Promise<MyHubRole> => ({ role: requireMember(hubId).role }),
      listMembers: async (hubId) => (
        requireHubAdministrator(hubId), state.members.filter((m) => m.hub_id === hubId).map(member)
      ),
      assignMember: async (hubId, payload) => {
        requireHubAdministrator(hubId);
        const user =
          payload.email !== undefined
            ? userToAddByEmail(payload.email)
            : userToAdd(payload.user_id);
        return member(setHubRole(hubId, user.id, payload.role));
      },
      removeMember: async (hubId, userId) => (requireHubAdministrator(hubId), removeMember(hubId, userId)),
      models: async (hubId) => (requireHubAdministrator(hubId), hubModelsOf(hubId)),
      changeModels: async (hubId, change) => {
        requireHubAdministrator(hubId);
        if (isArchived(hubId)) throw new ApiError("Hub is read-only", 403);
        // The policy and the embedding model are set when the hub is created: the server's schema refuses them.
        if (Object.keys(change).some((key) => key !== "answering_model")) {
          throw new ApiError("Only the answering model is changed", 422);
        }
        const next: FakeHubModels = structuredClone(modelsOf(hubId));
        if (change.answering_model === "installation_default") next.answering_model = "installation_default";
        else if (change.answering_model) {
          next.answering_model = permittedChoice(next.policy, change.answering_model, "answering");
        }
        state.hubModels[hubId] = next;
        return hubModelsOf(hubId);
      },
      directory: async () => {
        requireSystemAdministrator();
        return inDirectoryOrder().map(directoryEntry);
      },
      nameHubAdministrator: async (hubId, userId) => {
        requireSystemAdministrator();
        hub(hubId);
        if (hasActiveHubAdministrator(hubId)) {
          throw new ApiError(
            "This hub already has an active hub administrator. Hub roles in it are given by its hub administrators.",
            409
          );
        }
        return setHubRole(hubId, userToNameHubAdministrator(userId).id, "admin");
      },
      archive: async (hubId) => {
        const user = requireSystemAdministrator();
        const archived = hub(hubId);
        if (isArchived(hubId)) throw new ApiError("This hub is already archived.", 409);
        archived.archived_at = now();
        state.archivedBy[hubId] = user.id;
        return directoryEntry(archived);
      },
      bringBack: async (hubId) => {
        requireSystemAdministrator();
        const broughtBack = hub(hubId);
        if (!isArchived(hubId)) throw new ApiError("This hub is not archived.", 409);
        broughtBack.archived_at = null;
        delete state.archivedBy[hubId];
        return directoryEntry(broughtBack);
      },
    },
    pages: {
      list: async (hubId) => {
        requireUser();
        hub(hubId);
        const inView = state.pages.filter((p) => p.hub_id === hubId && !isDeleted(p));
        return isViewer(hubId) ? inView.filter(isShownToViewers).map(asCurrent) : inView;
      },
      get: async (hubId, pageId) => (requireUser(), pageFor(hubId, pageId)),
      create: async (hubId, payload) => {
        const user = requireUser();
        requireToChange(hubId);
        if (payload.parent_id) requireParent(hubId, payload.parent_id);
        const created = fakePage({
          hub_id: hubId,
          title: payload.title,
          content: payload.content ?? "",
          parent_id: payload.parent_id ?? null,
          created_by_id: user.id,
          latest_version_number: 0,
        });
        state.currentVersions[created.id] = null;
        appendVersion(created, user, created.content);
        state.pages.push(created);
        return withIndexStatus(created);
      },
      update: async (hubId, pageId, payload) => {
        // A parent_id that was sent, null included, is a move, which not every editor may make.
        const target =
          "parent_id" in payload ? requireToDisposeOf(hubId, pageId).target : (requireToChange(hubId), page(hubId, pageId));
        const parentId = payload.parent_id;
        // As the server moves a page: the move goes first, and if it is refused nothing is saved.
        if (parentId != null && parentId !== target.parent_id) {
          if (parentId === target.id) throw new ApiError("A page cannot be its own parent", 400);
          requireParent(hubId, parentId);
          if (withPagesUnder(target.id).includes(parentId)) {
            throw new ApiError("Cannot set a descendant page as parent", 400);
          }
        }
        const { content, ...rest } = payload;
        Object.assign(target, rest);
        // As on the server, only a change of the text writes a version; a rename or a move does not.
        if (content !== undefined && content !== target.content) appendVersion(target, requireUser(), content);
        else target.updated_at = now();
        return withIndexStatus(target);
      },
      remove: async (hubId, pageId) => {
        const { target, membership } = requireToDisposeOf(hubId, pageId);
        const user = requireUser();
        const deletedAt = new Date();
        const deletion: FakeDeletion = {
          id: nextId("deletion"),
          hub_id: hubId,
          deleted_by: briefOf(user),
          deleted_at: deletedAt.toISOString(),
          by_hub_administrator: membership.role === "admin",
          restorable_until: restorableUntil(state.restorableDays, deletedAt),
        };
        state.deletions.push(deletion);
        // A page under it deleted earlier keeps its own deletion.
        for (const id of withPagesUnder(target.id)) state.deletedPages[id] ??= deletion.id;
        erasePastTheirTime();
      },
      versions: async (hubId, pageId) => {
        requireUser();
        const served = pageFor(hubId, pageId);
        const versions = state.versions.filter((v) => v.page_id === pageId);
        if (!isViewer(hubId)) return versions;
        // A viewer lists the versions that have been current, the current one as the latest they can see.
        return versions
          .filter((v) => !state.neverCurrent.includes(v.id))
          .map((v) => withoutIndexStatus({ ...v, is_latest: v.version_number === served.latest_version_number }));
      },
      restoreVersion: async (hubId, pageId, versionId) => {
        const user = requireUser();
        requireChangeable(hubId);
        const target = page(hubId, pageId);
        const version = state.versions.find((v) => v.id === versionId) ?? raise(notFound("Version"));
        // Restoring creates a new version rather than rewriting history.
        target.title = version.title;
        appendVersion(target, user, version.content);
        return withIndexStatus(target);
      },
      tryAgain: async (hubId, pageId, versionId) => {
        requireToChange(hubId);
        const target = page(hubId, pageId);
        const version =
          state.versions.find((v) => v.id === versionId && v.page_id === pageId) ?? raise(notFound("Version"));
        return tryAgain(version, version.version_number === target.latest_version_number);
      },
    },
    deletedPages: {
      list: async (hubId) => {
        const membership = requireMember(hubId);
        if (membership.role === "viewer") throw new ApiError("Insufficient hub role", 403);
        erasePastTheirTime();
        return deletedEntries(hubId, membership);
      },
      get: async (hubId, pageId) => {
        // As the server: membership, then a deleted page the caller may restore (else "not found"), archived hub or not.
        const membership = requireMember(hubId);
        const target = restorable(hubId, membership).find((p) => p.id === pageId) ?? raise(notFound("Page"));
        return readOf(target, membership);
      },
      restore: async (hubId, pageId) => {
        // As the server: membership, then a deleted page the caller may restore (else "not found"), then the hub.
        const membership = requireMember(hubId);
        const target = restorable(hubId, membership).find((p) => p.id === pageId);
        if (!target) throw notFound("Page");
        const entry = entryOf(target);
        if (isArchived(hubId)) throw new ApiError("Hub is read-only", 403);
        const deletionId = state.deletedPages[pageId];
        for (const id of comesBackWith(pageId)) delete state.deletedPages[id];
        const restored = page(hubId, pageId);
        if (entry.parent_is_deleted) restored.parent_id = null;
        if (!Object.values(state.deletedPages).includes(deletionId)) {
          state.deletions = state.deletions.filter((d) => d.id !== deletionId);
        }
        return restored;
      },
    },
    gapReport: {
      read: async (hubId) => {
        if (requireMember(hubId).role === "viewer") throw new ApiError("Insufficient hub role", 403);
        recordsRead(hubId, "gap_report_viewed", {});
        return [...(state.gapReports[hubId] ?? [])];
      },
    },
    questionRecords: {
      list: async (hubId, filters = {}) => {
        requireHubAdministrator(hubId);
        const page = filters.page ?? 1;
        const matching = (state.questionRecords[hubId] ?? []).filter(
          (r) =>
            (!filters.end || r.end === filters.end) &&
            (!filters.from || r.asked_on >= filters.from) &&
            (!filters.to || r.asked_on <= filters.to)
        );
        const details: Record<string, string | number> = { page };
        for (const name of ["end", "from", "to"] as const) if (filters[name]) details[name] = filters[name];
        recordsRead(hubId, "question_records_viewed", details);
        return {
          records: structuredClone(matching.slice((page - 1) * 50, page * 50)),
          page,
          pages: Math.ceil(matching.length / 50),
          total: matching.length,
        };
      },
      export: async (hubId, format) => {
        requireHubAdministrator(hubId);
        const records = state.questionRecords[hubId] ?? [];
        recordsRead(hubId, "question_records_exported", { format });
        const filename = `question-records-${hubId}.${format}`;
        if (format === "json") {
          return { blob: new Blob([JSON.stringify(records)], { type: "application/json" }), filename };
        }
        return { blob: new Blob([recordsAsCsv(records)], { type: "text/csv; charset=utf-8" }), filename };
      },
    },
    needsAttention: {
      list: async (hubId) => {
        requireHubAdministrator(hubId);
        return needsAttentionOf(hubId);
      },
      takeOff: async (hubId, versionId) => {
        // As the server: the hub role, then a hub that is not archived, then a failed version on the list.
        takenOffTheList.add(onTheList(hubId, versionId, "failed").status);
      },
      approve: async (hubId, versionId) => {
        // As the server: a held version a newer save overtook is no longer on the list, and is refused with 409.
        const inHub = (pageId: string) =>
          state.pages.some((p) => p.id === pageId && p.hub_id === hubId && !isDeleted(p));
        const overtaken = (id: string) =>
          state.versions.some(
            (v) => v.id === id && v.index_status?.state === "held" && !v.is_latest && inHub(v.page_id)
          ) ||
          state.attachments.some(
            (a) =>
              inHub(a.page_id) &&
              versionsOf(a).some(
                (v) =>
                  v.id === id &&
                  v.index_status?.state === "held" &&
                  v.version_number !== newestVersionOf(a).version_number
              )
          );
        requireHubAdministrator(hubId);
        if (!isArchived(hubId) && overtaken(versionId)) {
          throw new ApiError("A newer version has been saved since. Only the newest version can be approved.", 409);
        }
        // It waits for the worker again, and `makeCurrent` makes it current.
        const { version, status } = onTheList(hubId, versionId, "held");
        version.index_status = indexStatus("queued", status);
      },
      reject: async (hubId, versionId, note) => {
        const { entry, version, status } = onTheList(hubId, versionId, "held");
        version.index_status = { ...indexStatus("rejected", status), note };
        if (entry.attachment_id === null) {
          const newest = withdraw(entry.page_id);
          queueIfLeft(newest, !(entry.page_id in state.currentVersions));
        } else {
          const newest = newestVersionOf(state.attachments.find((a) => a.id === entry.attachment_id)!);
          queueIfLeft(newest, newest.is_current);
        }
      },
    },
    attachments: {
      upload: async (hubId, pageId, file) => {
        const user = requireUser();
        requireToChange(hubId);
        const target = page(hubId, pageId);
        // As the server does: the name's extension tells the type, whatever type the browser gave the file.
        const { filename, kind } = await judgeUpload(file);
        const at = now();
        // Kept as the server stores it: under the type its name tells, whatever type the browser gave the file.
        const bytes = new Blob([file], { type: kind.contentType });
        // A version of a searchable type waits for the worker (`makeCurrent`); any other is current at once.
        const waits = kind.searchable;
        const version = (number: number): AttachmentVersionPublic => {
          const id = nextId("attachment-version");
          return {
            id,
            version_number: number,
            file_size: file.size,
            uploaded_by_name: displayName(user),
            created_at: at,
            is_current: !waits,
            index_status: indexStatus(waits ? "queued" : "not_searchable", { version_id: id, saved_at: at }),
          };
        };
        // A name the page has, in any letter case, takes a new version, under the name as uploaded.
        const named = state.attachments.find(
          (a) => a.page_id === target.id && foldedName(a.filename) === foldedName(filename)
        );
        if (named) {
          const earlier = versionsOf(named).map((v) => ({ ...v, is_current: v.is_current && waits }));
          const added = version(Math.max(...earlier.map((v) => v.version_number)) + 1);
          state.attachmentVersions[named.id] = [added, ...earlier];
          state.attachmentBytes[attachmentBytesKey(named.id, added.version_number)] = bytes;
          // The answer counts every version, so its count is the number of the version this upload created.
          const changed: Partial<AttachmentPublic> = {
            filename,
            updated_at: at,
            version_count: earlier.length + 1,
            ...(waits ? {} : { file_size: file.size, current_version_number: added.version_number }),
          };
          for (const entry of [named, ...target.attachments.filter((a) => a.id === named.id)]) {
            Object.assign(entry, changed);
          }
          return attachmentWithIndexStatus(named);
        }
        const created: AttachmentPublic = {
          id: nextId("att"),
          page_id: target.id,
          filename,
          content_type: kind.contentType,
          file_size: file.size,
          created_by_id: user.id,
          created_at: at,
          updated_at: at,
          is_image: kind.isImage,
          is_searchable: kind.searchable,
          version_count: 1,
          current_version_number: waits ? null : 1,
        };
        state.attachments.push(created);
        // The page's attachment references show an attachment once it has a current version.
        if (!waits) target.attachments.push(created);
        state.attachmentVersions[created.id] = [version(1)];
        state.attachmentBytes[attachmentBytesKey(created.id, 1)] = bytes;
        return attachmentWithIndexStatus(created);
      },
      list: async (hubId, pageId) => {
        requireMember(hubId);
        page(hubId, pageId);
        const listed = state.attachments
          .filter((a) => a.page_id === pageId)
          .sort((a, b) => b.created_at.localeCompare(a.created_at));
        // A viewer is served the attachments that have a current version, and no index status.
        if (isViewer(hubId)) {
          return listed.filter((a) => a.current_version_number !== null).map(asCurrentAttachment);
        }
        return listed.map(attachmentWithIndexStatus);
      },
      download: async (hubId, pageId, attachmentId) => {
        // As the backend does: the bytes are for the hub's current members, image or not; of a deleted page, an image
        // is for those who may restore it, and a document for nobody.
        const membership = requireMember(hubId);
        const deleted = restorable(hubId, membership).some((p) => p.id === pageId);
        if (!deleted) page(hubId, pageId);
        const att =
          state.attachments.find((a) => a.id === attachmentId && a.page_id === pageId) ?? raise(notFound("Attachment"));
        if (deleted && !att.is_image) throw notFound("Page");
        // The current version; while there is none, the newest, as the backend serves an editor.
        return bytesOf(att, att.current_version_number ?? att.version_count);
      },
      versions: async (hubId, pageId, attachmentId) => {
        const versions = versionsOf(attachmentToRead(hubId, pageId, attachmentId));
        if (!isViewer(hubId)) return [...versions];
        // A viewer lists the versions that have been current.
        return versions.filter(hasBeenCurrent).map(withoutIndexStatus);
      },
      tryAgain: async (hubId, pageId, attachmentId, versionId) => {
        requireToChange(hubId);
        const attachment = attachmentToRead(hubId, pageId, attachmentId);
        const version = versionsOf(attachment).find((v) => v.id === versionId) ?? raise(notFound("Attachment version"));
        return tryAgain(version, version === newestVersionOf(attachment));
      },
      downloadVersion: async (hubId, pageId, attachmentId, versionNumber) => {
        const att = attachmentToRead(hubId, pageId, attachmentId);
        if (!versionsOf(att).some((v) => v.version_number === versionNumber)) throw notFound("Attachment version");
        return bytesOf(att, versionNumber);
      },
      remove: async (hubId, pageId, attachmentId) => {
        // As the server does: membership, then the hub role, then an archived hub, then the attachment.
        requireToChange(hubId);
        // A deleted page is not found, as a page that does not exist.
        const onPage = page(hubId, pageId);
        const doomed =
          state.attachments.find((a) => a.id === attachmentId && a.page_id === onPage.id) ??
          raise(notFound("Attachment"));
        // Every version goes with it.
        state.attachments = state.attachments.filter((a) => a !== doomed);
        onPage.attachments = onPage.attachments.filter((a) => a.id !== doomed.id);
        for (const { version_number } of versionsOf(doomed)) {
          delete state.attachmentBytes[attachmentBytesKey(doomed.id, version_number)];
        }
        delete state.attachmentVersions[doomed.id];
      },
    },
    users: {
      list: async () => (requireSystemAdministrator(), [...state.users]),
      update: async (userId, payload) => {
        requireSystemAdministrator();
        const user = state.users.find((u) => u.id === userId) ?? raise(notFound("User"));
        Object.assign(user, payload);
        if (!user.is_active) delete state.rememberedBrowsers[user.id];
        return user;
      },
      resetAuthenticator: async (userId) => {
        const administrator = requireSystemAdministrator();
        const user = state.users.find((u) => u.id === userId) ?? raise(notFound("User"));
        if (user.id === administrator.id) {
          throw new ApiError("System administrators cannot reset their own authenticator", 400);
        }
        if (!user.has_authenticator) {
          throw new ApiError("This user has no authenticator set up.", 409, undefined, { code: "no_authenticator" });
        }
        removeAuthenticatorOf(user);
      },
    },
    twoStepSignIn: {
      settings: async () => (requireSystemAdministrator(), settings()),
      changeSettings: async ({ requirement, remembered_browser_days: days }) => {
        const user = requireSystemAdministrator();
        if (days != null && !(Number.isInteger(days) && days >= 1 && days <= 30)) {
          throw new ApiError("Input should be a whole number of days from 1 to 30", 422);
        }
        if (requirement === "required" && !user.has_authenticator) {
          throw new ApiError(
            "Set up your own authenticator before requiring two-step sign-in of everyone.",
            409,
            undefined,
            { code: "no_authenticator" }
          );
        }
        // What is left out stays as it is; for the period, null switches remembering off.
        if (requirement !== undefined) state.requirement = requirement;
        if (days !== undefined) state.rememberedBrowserDays = days;
        return settings();
      },
    },
    indexing: {
      overview: async () => {
        requireSystemAdministrator();
        const hubs = inDirectoryOrder().map((h) => ({
          id: h.id,
          name: h.name,
          ...NOTHING_WAITING,
          ...state.indexing[h.id],
          without_embedding_model: isWithoutEmbeddingModel(h.id),
        }));
        const delayedFor = (savedAt: string | null) => (savedAt ? Date.now() - Date.parse(savedAt) : 0);
        return {
          hubs,
          delayed_too_long: hubs.some((h) => delayedFor(h.oldest_delayed_saved_at) > DELAY_NOTICE_MINUTES * 60_000),
          delay_notice_minutes: DELAY_NOTICE_MINUTES,
        };
      },
      hurry: async () => {
        requireSystemAdministrator();
        state.hurried += 1;
        return { hurried: Object.values(state.indexing).reduce((sum, h) => sum + (h.delayed ?? 0), 0) };
      },
    },
    providers: {
      list: async () => (requireSystemAdministrator(), structuredClone(state.providers)),
      switchingOff: async (name) => (requireSystemAdministrator(), { ...providerNamed(name).hubs }),
      switchOff: async (name) => {
        const by = requireSystemAdministrator();
        const provider = providerNamed(name);
        if (provider.location !== "cloud") {
          throw new ApiError("An on-premises provider cannot be switched off", 400);
        }
        // Its answering hubs get the installation's default answering model, which is on-premises; the hubs it indexes
        // keep their embedding model and are without it while it is off, as on the server.
        const defaults = state.providers.find((p) => p.location === "on_premises");
        if (defaults) defaults.hubs.answering += provider.hubs.answering;
        recordProviderEvent("provider_switched_off", by, name, { hubs_given_the_default: provider.hubs.answering });
        provider.switched_on = false;
        provider.hubs = { ...provider.hubs, answering: 0 };
        for (const models of Object.values(state.hubModels)) {
          // A replaced answering model follows the default, as the server keeps it.
          if (answeringOf(models).provider === name) models.answering_model = "installation_default";
        }
        return structuredClone(provider);
      },
      switchOn: async (name) => {
        const by = requireSystemAdministrator();
        const provider = providerNamed(name);
        recordProviderEvent("provider_switched_on", by, name);
        provider.switched_on = true;
        return structuredClone(provider);
      },
    },
    periodOfRestoring: {
      get: async () => (requireSystemAdministrator(), { restorable_days: state.restorableDays }),
      set: async (days) => {
        requireSystemAdministrator();
        if (!(Number.isInteger(days) && days >= 1 && days <= 365)) {
          throw new ApiError("Input should be a whole number of days from 1 to 365", 422);
        }
        state.restorableDays = days;
        return { restorable_days: days };
      },
    },
    questionRecordsPeriod: {
      get: async () => (requireSystemAdministrator(), { kept_days: state.questionRecordsKeptDays }),
      set: async (days) => {
        requireSystemAdministrator();
        if (!(Number.isInteger(days) && days >= 1 && days <= 3650)) {
          throw new ApiError("Input should be a whole number of days from 1 to 3650", 422);
        }
        state.questionRecordsKeptDays = days;
        return { kept_days: days };
      },
    },
    linkLifetimes: {
      get: async () => (requireSystemAdministrator(), { ...state.linkLifetimes }),
      set: async ({ invitation_hours, reset_link_hours }) => {
        requireSystemAdministrator();
        const within = (hours: number, most: number) => Number.isInteger(hours) && hours >= 1 && hours <= most;
        if (!(within(invitation_hours, 720) && within(reset_link_hours, 24))) {
          throw new ApiError("Input should be a whole number of hours: 1 to 720 for an invitation, 1 to 24 for a reset", 422);
        }
        state.linkLifetimes = { invitation_hours, reset_link_hours };
        return { ...state.linkLifetimes };
      },
    },
    securityEvents: {
      list: async (filters = {}) => {
        requireSystemAdministrator();
        const page = filters.page ?? 1;
        const at = (iso: string) => Date.parse(iso);
        const matching = state.securityEvents
          .filter(
            (e) =>
              (!filters.type || e.type === filters.type) &&
              (!filters.hub_id || e.hub?.id === filters.hub_id) &&
              (!filters.actor_id || e.actor?.id === filters.actor_id) &&
              (!filters.outcome || e.outcome === filters.outcome) &&
              (!filters.from || at(e.occurred_at) >= at(filters.from)) &&
              (!filters.to || at(e.occurred_at) < at(filters.to))
          )
          .reverse();
        return {
          events: structuredClone(matching.slice((page - 1) * 50, page * 50)),
          page,
          pages: Math.ceil(matching.length / 50),
          total: matching.length,
        };
      },
    },
    usage: {
      read: async () => (requireSystemAdministrator(), structuredClone(state.usage)),
    },
    invitations: {
      create: async (payload) => {
        requireUser();
        const email = payload.email.toLowerCase();
        const existing = state.users.find((u) => u.email.toLowerCase() === email);
        if (existing && !existing.is_active) {
          throw new ApiError("A deactivated user has this email address", 409, undefined, {
            code: USER_DEACTIVATED,
            user: { id: existing.id, email: existing.email, full_name: existing.full_name },
          });
        }
        if (existing) throw new ApiError("A user with this email address already exists", 409);
        if (state.invitations.some((i) => i.email === email && i.status === "pending")) {
          throw new ApiError(
            "This email address already has an invitation. Send it again instead of inviting anew",
            409
          );
        }
        const invitation = fakeInvitation({
          email,
          role: payload.role ?? "user",
          invited_by: briefOf(requireUser()),
          expires_at: new Date(Date.now() + state.linkLifetimes.invitation_hours * HOUR_MS).toISOString(),
        });
        state.invitations.push(invitation);
        return invitation;
      },
      list: async () => {
        requireUser();
        return state.invitations
          .filter((i) => i.status === "pending")
          .map((i) => ({ ...i, expired: Date.parse(i.expires_at) <= Date.now() }))
          .reverse();
      },
      resend: async (invitationId) => {
        const sender = requireUser();
        const invitation = pendingInvitation(invitationId);
        // The link sent before stops working; the new one travels by email only, so no token is known here.
        for (const [token, id] of Object.entries(state.invitationTokens)) {
          if (id === invitationId) delete state.invitationTokens[token];
        }
        invitation.expires_at = new Date(Date.now() + state.linkLifetimes.invitation_hours * HOUR_MS).toISOString();
        invitation.invited_by = briefOf(sender);
        return invitation;
      },
      revoke: async (invitationId) => {
        requireUser();
        pendingInvitation(invitationId).status = "revoked";
      },
      // No session is needed.
      accept: async (payload) => {
        const invitation = state.invitations.find((i) => i.id === state.invitationTokens[payload.token]);
        if (
          !invitation ||
          invitation.status !== "pending" ||
          Date.parse(invitation.expires_at) <= Date.now() ||
          state.users.some((u) => u.email === invitation.email)
        ) {
          // As the backend does: one answer, whatever made the link unusable.
          throw new ApiError("This invitation is no longer valid. Ask a system administrator for a new one", 410);
        }
        // The rule knows the invited address and the name just entered; a refusal leaves the invitation pending.
        refuseByThePasswordRule(payload.password, { email: invitation.email, name: payload.full_name });
        const user = fakeUser({ email: invitation.email, full_name: payload.full_name, role: invitation.role });
        state.users.push(user);
        invitation.status = "accepted";
        return sessionOf(user);
      },
    },
    aiNotice: {
      read: async () => {
        const user = requireUser();
        return fakeAiNotice(state.questionRecordsKeptDays, !state.aiNoticeNotAcknowledgedBy.includes(user.id));
      },
      acknowledge: async (shown) => {
        const user = requireUser();
        if (shown.version !== AI_NOTICE_VERSION || shown.kept_days !== state.questionRecordsKeptDays) {
          throw new ApiError("The AI notice has changed since it was shown. Read it again.", 409, undefined, {
            code: AI_NOTICE_CHANGED,
          });
        }
        state.aiNoticeNotAcknowledgedBy = state.aiNoticeNotAcknowledgedBy.filter((id) => id !== user.id);
        return { acknowledged_at: now(), version: AI_NOTICE_VERSION, kept_days: state.questionRecordsKeptDays };
      },
    },
    chat: {
      limits: async () => {
        requireUser();
        return { question_max_chars: state.questionMaxChars };
      },
      listSessions: async (hubId) => {
        requireUser();
        return state.sessions.filter((s) => s.hub_id === hubId);
      },
      createSession: async (payload) => {
        const user = requireUser();
        requireTakesQuestions(payload.hub_id, new ApiError("Hub access required", 403));
        const session: ChatSessionPublic = {
          id: nextId("session"),
          user_id: user.id,
          hub_id: payload.hub_id,
          title: payload.title ?? null,
          created_at: now(),
          updated_at: now(),
        };
        state.sessions.push(session);
        return session;
      },
      getSession: async (sessionId) => {
        requireUser();
        const session = state.sessions.find((s) => s.id === sessionId) ?? raise(notFound("Chat session"));
        return { ...session, messages: state.messages.filter((m) => m.session_id === sessionId) };
      },
      renameSession: async (sessionId, title) => {
        requireUser();
        const session = state.sessions.find((s) => s.id === sessionId) ?? raise(notFound("Chat session"));
        // Its updated_at stays, as on the server: a new title does not move the session in the list.
        title = title.trim();
        if (!title || title.length > 255) throw new ApiError("A title has from 1 to 255 characters", 422);
        session.title = title;
        return { ...session };
      },
      deleteSession: async (sessionId) => {
        requireUser();
        state.sessions = state.sessions.filter((s) => s.id !== sessionId);
      },
      sendMessage: (sessionId, payload) => ({
        async *[Symbol.asyncIterator]() {
          // The limit per address refuses before anything else, as the server's middleware does.
          if (state.refusedByAddressRateUntil) throw limitRefusal(ADDRESS_RATE, state.refusedByAddressRateUntil);
          requireUser();
          const session = state.sessions.find((s) => s.id === sessionId) ?? raise(notFound("Chat session"));
          // Refused before the question is kept. Without membership the chat session is out of reach, as on the server.
          requireTakesQuestions(session.hub_id, notFound("Chat session"));
          if (state.aiNoticeNotAcknowledgedBy.includes(state.currentUser!.id)) {
            throw new ApiError('Read the AI notice and press "I understand" before you ask.', 403, undefined, {
              code: AI_NOTICE_NOT_ACKNOWLEDGED,
            });
          }
          // Past the notice, before the question is kept: as on the server, length and then questions per minute.
          const length = [...payload.content].length;
          if (length > state.questionMaxChars) {
            const longest = state.questionMaxChars.toLocaleString("en-US");
            const sentence = `A question can be at most ${longest} characters long. This one is ${length.toLocaleString("en-US")}.`;
            throw new ApiError(sentence, 422, undefined, { code: QUESTION_LENGTH, retryAt: null });
          }
          if (state.refusedByQuestionRateUntil) {
            const until = state.refusedByQuestionRateUntil;
            const utc = `${until.slice(11, 16)} UTC`;
            const sentence = `You have asked 20 questions in the last minute. You can ask again at ${utc}.`;
            throw limitRefusal(QUESTION_RATE, until, sentence, { questions: 20 });
          }
          if (state.refusedByDailyTokens) {
            const { code, until } = state.refusedByDailyTokens;
            const who = code === USER_DAILY_TOKENS ? "You have" : "This hub has";
            const sentence = `${who} used today's allowance of the assistant. You can ask again at ${until.slice(11, 16)} UTC.`;
            throw limitRefusal(code, until, sentence);
          }
          state.messages.push({
            id: nextId("msg"),
            session_id: sessionId,
            role: "user",
            content: payload.content,
            sources: null,
            created_at: now(),
            updated_at: now(),
          });
          for (const event of state.chatReplies) {
            // Asked before each further part, as the server asks: an answer ends when its hub is archived, or loses
            // its embedding model with that sentence.
            if (isArchived(session.hub_id)) {
              yield { type: "error", content: "You no longer have access to this hub" };
              return;
            }
            if (isWithoutEmbeddingModel(session.hub_id)) {
              yield { type: "error", content: HUB_WITHOUT_EMBEDDING_MODEL };
              return;
            }
            yield event;
          }
        },
      }),
    },
  };
  return api;
}

function raise(err: Error): never {
  throw err;
}
