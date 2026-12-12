import { ApiError, defaultMessageForStatus, limitSentence, type ApiRefusal, type DeactivatedUser } from "./errors";
import type {
  AiNotice,
  SecurityEventFilters,
  QuestionRecordFilters,
  QuestionRecordsPage,
  QuestionRecordsExport,
  QuestionRecordsFormat,
  SecurityEventsPage,
  Usage,
  UsagePeriod,
  AiNoticeAcknowledgment,
  AttachmentPublic,
  AttachmentVersionPublic,
  AuthenticatorSetUp,
  AuthenticatorSetUpCompleted,
  ChatLimits,
  ChatMessageCreatePayload,
  ChatSessionCreatePayload,
  ChatSessionDetailPublic,
  ChatSessionPublic,
  ChatStreamEvent,
  DeletedPagePublic,
  DeletedPageRead,
  Gap,
  HubCreatePayload,
  HubDirectoryEntry,
  HubMemberPublic,
  HubMembershipAssignPayload,
  HubMembershipPublic,
  HubModels,
  HubModelsChange,
  HubPublic,
  HubRead,
  HubsByUse,
  ModelChoice,
  IndexStatusPublic,
  IndexingOverview,
  InvitationAcceptPayload,
  InvitationCreatePayload,
  InvitationListed,
  InvitationPublic,
  LinkLifetimes,
  SessionTimes,
  AttachmentLimits,
  IndexingSettings,
  AssistantSettings,
  UsageLimits,
  Lockout,
  PasswordRule,
  RequestLimit,
  LinkInterval,
  MailSettings,
  MailSettingsChange,
  MailTestOutcome,
  Me,
  MyHubRole,
  NeedsAttentionEntry,
  PageCreatePayload,
  PagePublic,
  PageUpdatePayload,
  PageVersionPublic,
  PasswordAndCodePayload,
  PasswordChangePayload,
  PasswordResetPayload,
  PeriodOfRestoring,
  ProviderPublic,
  ProviderRegistration,
  ProviderChange,
  ModelRegistration,
  ModelSaved,
  QuestionRecordsPeriod,
  SignInAnswer,
  SignInPayload,
  SignInResult,
  TwoStepSignInSettings,
  UserAdminUpdatePayload,
  UserPublic,
} from "./types";

export interface ApiClientConfig {
  /**
   * Called when a request made in a session is rejected with 401. The session is a cookie the browser
   * keeps (HttpOnly): it goes with every request, and no script reads it.
   */
  onUnauthorized?: () => void;
  /** Prefix for ordinary requests. Defaults to the Next.js `/api` proxy. */
  baseUrl?: string;
  /** Prefix for streaming requests, which may need to bypass a buffering proxy. */
  streamBaseUrl?: string;
  fetch?: typeof fetch;
}

export interface StreamOptions {
  signal?: AbortSignal;
}

export interface ApiClient {
  auth: {
    /**
     * `code` is the code from the user's authenticator. Without it, a user who has an authenticator
     * is refused with the code "code_needed": send the address and the password again with the code.
     * That refusal says for how many days a browser is remembered, or null while remembering is off.
     * A recovery code goes in the place of `code`; the result then says how many are left.
     * A remembered browser sends its token and is not asked for a code. When the browser asks to be
     * remembered and the code is from the authenticator, the result carries a token for it to keep.
     */
    signIn(payload: SignInPayload): Promise<SignInResult>;
    /** The user whose session the browser's cookie carries. Rejects with status 401 when there is none. */
    me(): Promise<Me>;
    /** The shortest and the longest password that may be set now. Open to anyone, signed in or not. */
    passwordRule(): Promise<PasswordRule>;
    /** Ends the session the browser's cookie carries, and the server clears the cookie. Works without a session too. */
    signOut(): Promise<void>;
    /**
     * Sets the signed-in user's own password. Every session of the user ends; the server gives this
     * browser a new one, so it stays signed in.
     */
    changePassword(payload: PasswordChangePayload): Promise<void>;
    /**
     * Begins setting up the signed-in user's authenticator, proving their password.
     * Sign-in stays as it is until a first code is confirmed; beginning again replaces the secret.
     * A set-up session sends no password: it was opened with it a moment ago.
     */
    beginAuthenticatorSetUp(password?: string): Promise<AuthenticatorSetUp>;
    /**
     * Completes set-up with a first code from the authenticator. Resolves with the user's recovery codes,
     * which no later request returns. An ordinary session stays as it is; for a set-up session the server
     * sets the cookie of the ordinary session that replaces it.
     */
    completeAuthenticatorSetUp(code: string): Promise<AuthenticatorSetUpCompleted>;
    /**
     * A new set of recovery codes for the signed-in user, proving their password and a code
     * from the authenticator. The old set is void from that moment.
     */
    newRecoveryCodes(payload: PasswordAndCodePayload): Promise<string[]>;
    /**
     * Begins moving the signed-in user's authenticator to another device, proving their password and
     * a code from the authenticator they have. That one keeps working until a first code from the new
     * device is given to `completeAuthenticatorSetUp`, which then resolves with a new set of recovery codes.
     */
    beginAuthenticatorMove(payload: PasswordAndCodePayload): Promise<AuthenticatorSetUp>;
    /**
     * Turns the signed-in user's authenticator off, proving their password and a code from it.
     * The recovery codes go with it; sign-in is the password alone again.
     */
    turnOffAuthenticator(payload: PasswordAndCodePayload): Promise<void>;
    /** Forgets all remembered browsers of the signed-in user: each is asked for a code at its next sign-in. */
    forgetRememberedBrowsers(): Promise<void>;
    /**
     * Asks for a reset link to be emailed to the address. Needs no session.
     * Resolves the same way whether or not the address belongs to a user.
     */
    requestPasswordReset(email: string): Promise<void>;
    /**
     * Asks for an unlock link to be emailed to the address typed to sign in. Needs no session.
     * Resolves the same way whatever the address, locked out or not.
     */
    requestUnlockLink(email: string): Promise<void>;
    /**
     * Uses an unlock link: the lockout of its user's address ends. Needs no session and gives none.
     * Rejects with kind "gone" when the link is no longer valid.
     */
    unlock(token: string): Promise<void>;
    /**
     * Sets the password of the user the reset link was sent to. Needs no session and gives none:
     * the person signs in with the new password. Rejects with kind "gone" when the link is no longer valid.
     */
    resetPassword(payload: PasswordResetPayload): Promise<void>;
  };
  hubs: {
    list(): Promise<HubPublic[]>;
    get(hubId: string): Promise<HubRead>;
    create(payload: HubCreatePayload): Promise<HubPublic>;
    myRole(hubId: string): Promise<MyHubRole>;
    /** The hub's members with their names and email addresses, for its hub administrators. */
    listMembers(hubId: string): Promise<HubMemberPublic[]>;
    /** Give a hub role: to a new member by exact email address, or to anyone by user id. */
    assignMember(hubId: string, payload: HubMembershipAssignPayload): Promise<HubMemberPublic>;
    /**
     * Remove a member from the hub, the caller themselves included: the access ends, nothing is erased.
     * Refused for the hub's last active hub administrator.
     */
    removeMember(hubId: string, userId: string): Promise<void>;
    /** The hub's model policy and models, for its hub administrators, archived hub or not. */
    models(hubId: string): Promise<HubModels>;
    /** Changes the answering model, refused in an archived hub and with 400 for a model the policy does not permit. */
    changeModels(hubId: string, change: HubModelsChange): Promise<HubModels>;
    /** The hub directory: every hub, for system administrators only. */
    directory(): Promise<HubDirectoryEntry[]>;
    /**
     * A system administrator names `userId` hub administrator of a hub that has no active one.
     * Refused for a hub that has one: there, hub roles are given by its hub administrators.
     */
    nameHubAdministrator(hubId: string, userId: string): Promise<HubMembershipPublic>;
    /**
     * A system administrator archives a hub, a member of it or not. Answers with the hub's entry of the
     * hub directory as it now is. Refused for a hub that is already archived.
     */
    archive(hubId: string): Promise<HubDirectoryEntry>;
    /** A system administrator brings an archived hub back, whoever archived it. Refused for a hub that is not archived. */
    bringBack(hubId: string): Promise<HubDirectoryEntry>;
  };
  pages: {
    list(hubId: string): Promise<PagePublic[]>;
    get(hubId: string, pageId: string): Promise<PagePublic>;
    create(hubId: string, payload: PageCreatePayload): Promise<PagePublic>;
    update(hubId: string, pageId: string, payload: PageUpdatePayload): Promise<PagePublic>;
    remove(hubId: string, pageId: string): Promise<void>;
    versions(hubId: string, pageId: string): Promise<PageVersionPublic[]>;
    restoreVersion(hubId: string, pageId: string, versionId: string): Promise<PagePublic>;
    /** Indexes a failed version again while it is the newest of its page, for an editor or a hub administrator. */
    tryAgain(hubId: string, pageId: string, versionId: string): Promise<IndexStatusPublic>;
  };
  deletedPages: {
    /** The deleted pages of the hub the caller may restore, most recently deleted first. */
    list(hubId: string): Promise<DeletedPagePublic[]>;
    /** A deleted page the caller may restore, as it was when it was deleted, with the pages that would come back with it. */
    get(hubId: string, pageId: string): Promise<DeletedPageRead>;
    /** Brings a listed deleted page back with the pages that went with it; answers with the page. */
    restore(hubId: string, pageId: string): Promise<PagePublic>;
  };
  needsAttention: {
    /** The hub's failed and held versions that are the newest of their page or attachment, newest saved first; hub administrators only. */
    list(hubId: string): Promise<NeedsAttentionEntry[]>;
    /** Takes a failed version off the list; its index status stays failed. Refused in an archived hub. */
    takeOff(hubId: string, versionId: string): Promise<void>;
    /**
     * Approves a held version as a whole: it becomes current once the worker has run, and its fragments hold no later
     * version of its page or attachment. Refused in an archived hub, and with 409 once a newer save overtook it.
     */
    approve(hubId: string, versionId: string): Promise<void>;
    /** Rejects a held version as a whole, with a short note to its editor or none: it never becomes current. Refused in an archived hub. */
    reject(hubId: string, versionId: string, note: string | null): Promise<void>;
  };
  gapReport: {
    /** The hub's gaps, most asked first; editors and hub administrators only, archived hub or not. */
    read(hubId: string): Promise<Gap[]>;
  };
  questionRecords: {
    /** The hub's question records, newest first, 50 a page, filtered; hub administrators only, archived hub or not. */
    list(hubId: string, filters?: QuestionRecordFilters): Promise<QuestionRecordsPage>;
    /** Every record of the hub still kept, newest first, as a CSV or JSON file; hub administrators only. */
    export(hubId: string, format: QuestionRecordsFormat): Promise<QuestionRecordsExport>;
  };
  attachments: {
    upload(hubId: string, pageId: string, file: File): Promise<AttachmentPublic>;
    /** The page's attachments, newest first, for every member who reads the page. */
    list(hubId: string, pageId: string): Promise<AttachmentPublic[]>;
    /**
     * The attachment's bytes, fetched with the session: the only way they are
     * had, an image shown in a page included. The blob's type is the
     * attachment's content type.
     */
    download(hubId: string, pageId: string, attachmentId: string): Promise<Blob>;
    /** The attachment's versions, newest first. */
    versions(hubId: string, pageId: string, attachmentId: string): Promise<AttachmentVersionPublic[]>;
    /**
     * The bytes of one attachment version, fetched with the session. The server sends them as a download,
     * an image included, under a name that carries the version's number.
     */
    downloadVersion(hubId: string, pageId: string, attachmentId: string, versionNumber: number): Promise<Blob>;
    /** Indexes a failed version again while it is the newest of its attachment, for an editor or a hub administrator. */
    tryAgain(hubId: string, pageId: string, attachmentId: string, versionId: string): Promise<IndexStatusPublic>;
    /** Deletes the attachment with every version, for an editor or a hub administrator. No call deletes one version. */
    remove(hubId: string, pageId: string, attachmentId: string): Promise<void>;
  };
  users: {
    list(): Promise<UserPublic[]>;
    update(userId: string, payload: UserAdminUpdatePayload): Promise<UserPublic>;
    /**
     * Resets another user's authenticator: it, their recovery codes and their remembered browsers are removed.
     * Refused for oneself, and with the code `no_authenticator` for a user who has none.
     */
    resetAuthenticator(userId: string): Promise<void>;
  };
  twoStepSignIn: {
    /** The wiki-wide settings of two-step sign-in, for system administrators only. */
    settings(): Promise<TwoStepSignInSettings>;
    /**
     * Changes the settings named; what is left out stays as it is. `required` is refused with the code
     * "no_authenticator" unless the caller has an authenticator. The period of remembered browsers is
     * 1 to 30 days, or null to switch remembering off. Resolves with the settings as they are now.
     */
    changeSettings(settings: Partial<TwoStepSignInSettings>): Promise<TwoStepSignInSettings>;
  };
  indexing: {
    /** The indexing overview, for system administrators only. */
    overview(): Promise<IndexingOverview>;
    /** Makes every delayed row of indexing work across the wiki due now, for system administrators only. */
    hurry(): Promise<{ hurried: number }>;
  };
  providers: {
    /** The registry of providers, in the order registered, for system administrators only; empty with no model registered. */
    list(): Promise<ProviderPublic[]>;
    /** How many hubs switching the provider off would change now. */
    switchingOff(name: string): Promise<HubsByUse>;
    /**
     * Switches a cloud provider off: the hubs that answer by it get the installation's default answering model; those
     * it indexes are without their embedding model while it is off. The on-premises provider is refused. Resolves
     * with the provider's entry as it is now.
     */
    switchOff(name: string): Promise<ProviderPublic>;
    /** Switches a provider on again; no hub changes. Resolves with the provider's entry as it is now. */
    switchOn(name: string): Promise<ProviderPublic>;
    /**
     * Registers a provider, with no models yet; refused with the rule's sentence. Its kind and location never change
     * afterwards; the access key is never shown again.
     */
    register(provider: ProviderRegistration): Promise<ProviderPublic>;
    /** Changes a provider's address, access key, or both; a null access key removes it. */
    change(name: string, change: ProviderChange): Promise<ProviderPublic>;
    /** Removes a provider with its models; refused, naming the hubs, while a hub uses any of them. */
    remove(name: string): Promise<void>;
    /**
     * Adds a model to a provider; refused with the rule's sentence. Resolves with the provider and a warning when the
     * provider does not serve the model or could not be asked: the model is saved all the same.
     */
    addModel(name: string, model: ModelRegistration): Promise<ModelSaved>;
    /** Removes a model of a provider; refused, naming the hubs, while a hub uses it. */
    removeModel(name: string, model: string, purpose: ModelRegistration["purpose"]): Promise<void>;
    /**
     * Names the installation's default answering or embedding model, an on-premises model of that purpose. Hubs that
     * follow the default answering model answer by the new one; every hub keeps its embedding model, and only hubs
     * created afterwards start with the new one. Resolves with the registry as it is now.
     */
    nameDefault(purpose: "answering" | "embedding", model: ModelChoice): Promise<ProviderPublic[]>;
    /** Sets the relevance or the checking limit, from 0 to 1. Resolves with the registry as it is now. */
    setLimit(which: "relevance" | "checking", limit: number): Promise<ProviderPublic[]>;
  };
  periodOfRestoring: {
    /** For how many days a deleted page can be restored, for system administrators only. */
    get(): Promise<PeriodOfRestoring>;
    /** Sets it, 1 to 365 days, for deletions made from now on. Resolves with the period as it is now. */
    set(restorableDays: number): Promise<PeriodOfRestoring>;
  };
  questionRecordsPeriod: {
    /** For how many days a question record is kept, for system administrators only. */
    get(): Promise<QuestionRecordsPeriod>;
    /** Sets it, 1 to 3650 days, for records made from now on. Resolves with the period as it is now. */
    set(keptDays: number): Promise<QuestionRecordsPeriod>;
  };
  linkLifetimes: {
    /** For how many hours an invitation link and a reset link work, for system administrators only. */
    get(): Promise<LinkLifetimes>;
    /** Sets both, for links sent from now on. Resolves with the lifetimes as they are now. */
    set(lifetimes: LinkLifetimes): Promise<LinkLifetimes>;
  };
  sessionTimes: {
    /** How long a session lasts unused and at most, for system administrators only. */
    get(): Promise<SessionTimes>;
    /** Sets both, for every session from its next request. Resolves with the times as they are now. */
    set(times: SessionTimes): Promise<SessionTimes>;
  };
  attachmentLimits: {
    /** The largest attachment and the largest an Office file may unpack to, in MB, for system administrators only. */
    get(): Promise<AttachmentLimits>;
    /** Sets both, for uploads from now on. Resolves with the limits as they are now. */
    set(limits: AttachmentLimits): Promise<AttachmentLimits>;
  };
  indexingSettings: {
    /** When a delay is noticed, how many versions a hub may have waiting, and the passage size and overlap, for system
     * administrators only. */
    get(): Promise<IndexingSettings>;
    /** Sets them; the passage size for versions indexed from now on. Resolves with the settings as they are now. */
    set(settings: IndexingSettings): Promise<IndexingSettings>;
  };
  assistant: {
    /** What the assistant is given and waits for, for system administrators only. */
    get(): Promise<AssistantSettings>;
    /** Sets them all, for questions from now on. Resolves with them as they are now. */
    set(settings: AssistantSettings): Promise<AssistantSettings>;
  };
  usageLimits: {
    /** The questions per minute, a person's daily token quota and a hub's daily token budget, for system administrators only. */
    get(): Promise<UsageLimits>;
    /** Sets them all, for questions from now on. Resolves with them as they are now. */
    set(limits: UsageLimits): Promise<UsageLimits>;
  };
  /** The lockout, for system administrators only; `set` resolves with it as it is now. */
  lockout: { get(): Promise<Lockout>; set(lockout: Lockout): Promise<Lockout> };
  /** The shortest and longest password, for system administrators only; `set` resolves with them as they are now. */
  passwordRule: { get(): Promise<PasswordRule>; set(rule: PasswordRule): Promise<PasswordRule> };
  /** The requests one address may send a minute, for system administrators only. */
  requestLimit: { get(): Promise<RequestLimit>; set(limit: RequestLimit): Promise<RequestLimit> };
  /** The shortest time between two emailed links, for system administrators only. */
  linkInterval: { get(): Promise<LinkInterval>; set(interval: LinkInterval): Promise<LinkInterval> };
  mailSettings: {
    /** The mail server in force, for system administrators only; of the password only whether it is set. */
    get(): Promise<MailSettings>;
    /** Sets it, from the next mail sent: the password is set when given, cleared when null, kept when left out. */
    set(change: MailSettingsChange): Promise<MailSettings>;
    /** Sends a test mail to the caller's own address; resolves with whether the mail server took it. */
    sendTestMail(): Promise<MailTestOutcome>;
  };
  securityEvents: {
    /** The security events, newest first, 50 a page, filtered; for system administrators only. */
    list(filters?: SecurityEventFilters): Promise<SecurityEventsPage>;
  };
  usage: {
    /** The questions and tokens per hub and per person over the period; for system administrators only. */
    read(period?: UsagePeriod): Promise<Usage>;
  };
  invitations: {
    /** Emails the address an invitation. Fails, creating nothing, when the email cannot be sent. */
    create(payload: InvitationCreatePayload): Promise<InvitationPublic>;
    /** The invitations that still need attention: pending ones, expired or not. Accepted and revoked ones are absent. */
    list(): Promise<InvitationListed[]>;
    /**
     * Emails a new link: the one sent before stops working and its lifetime starts anew.
     * Fails, leaving the invitation as it was, when the email cannot be sent.
     */
    resend(invitationId: string): Promise<InvitationPublic>;
    /** Makes the invitation's link invalid at once and frees its address to be invited again. */
    revoke(invitationId: string): Promise<void>;
    /**
     * Makes the invited person a user and returns their session, as `auth.signIn` does:
     * a set-up session while two-step sign-in is required.
     * Needs no session. Rejects with kind "gone" when the link is no longer valid.
     */
    accept(payload: InvitationAcceptPayload): Promise<SignInResult>;
  };
  aiNotice: {
    /** The AI notice as it is now, and whether the caller has acknowledged it. */
    read(): Promise<AiNotice>;
    /**
     * "I understand" of the notice the caller was shown, by its version and period, once for every hub. Refused with
     * the code `ai_notice_changed` when that is no longer the notice as it is now.
     */
    acknowledge(shown: Pick<AiNotice, "version" | "kept_days">): Promise<AiNoticeAcknowledgment>;
  };
  chat: {
    /** What the question box keeps to, as the installation sets it. */
    limits(): Promise<ChatLimits>;
    listSessions(hubId: string): Promise<ChatSessionPublic[]>;
    createSession(payload: ChatSessionCreatePayload): Promise<ChatSessionPublic>;
    getSession(sessionId: string): Promise<ChatSessionDetailPublic>;
    /** The owner gives the session a new title; the session keeps its place in the list. */
    renameSession(sessionId: string, title: string): Promise<ChatSessionPublic>;
    deleteSession(sessionId: string): Promise<void>;
    /**
     * Streams server-sent events until a `done` or `error` event arrives. Refused with the code
     * `ai_notice_not_acknowledged` until the caller has acknowledged the AI notice.
     */
    sendMessage(
      sessionId: string,
      payload: ChatMessageCreatePayload,
      options?: StreamOptions
    ): AsyncIterable<ChatStreamEvent>;
  };
}

/** "none": a request made outside a session (signing in, a link from an email), whose 401 says nothing about one. */
type Auth = { kind: "session" } | { kind: "none" };

interface SendOptions {
  method?: string;
  body?: BodyInit;
  headers?: Record<string, string>;
  auth?: Auth;
  base?: "default" | "stream";
  signal?: AbortSignal;
}

export function createApiClient(config: ApiClientConfig): ApiClient {
  const baseUrl = config.baseUrl ?? "/api";
  const streamBaseUrl = config.streamBaseUrl ?? baseUrl;
  const doFetch = config.fetch ?? ((input, init) => fetch(input, init));

  /** Performs the HTTP exchange and turns every failure into an ApiError. */
  async function send(path: string, options: SendOptions = {}): Promise<Response> {
    const auth = options.auth ?? { kind: "session" };
    const headers: Record<string, string> = { ...options.headers };

    if (typeof options.body === "string" && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }

    const prefix = options.base === "stream" ? streamBaseUrl : baseUrl;
    let res: Response;
    try {
      res = await doFetch(`${prefix}${path}`, {
        method: options.method ?? "GET",
        body: options.body,
        headers,
        // The session cookie goes along, also to the stream base URL, which may be another origin.
        credentials: "include",
        signal: options.signal,
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") throw err;
      throw ApiError.network();
    }

    if (!res.ok) {
      const error = await errorFromResponse(res);
      if (res.status === 401 && auth.kind === "session") config.onUnauthorized?.();
      throw error;
    }
    return res;
  }

  async function request<T>(path: string, options?: SendOptions): Promise<T> {
    const res = await send(path, options);
    if (res.status === 204 || res.headers.get("content-length") === "0") {
      return undefined as T;
    }
    return (await res.json()) as T;
  }

  const json = (value: unknown): BodyInit => JSON.stringify(value);

  async function me(): Promise<Me> {
    return request<Me>("/auth/me");
  }

  async function* streamEvents(res: Response): AsyncGenerator<ChatStreamEvent> {
    const reader = res.body?.getReader();
    if (!reader) throw new ApiError("No response body", res.status, "unknown");
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";
        for (const line of lines) {
          const event = parseSseLine(line);
          if (!event) continue;
          yield event;
          if (event.type === "done" || event.type === "error") return;
        }
      }
    } finally {
      reader.releaseLock();
    }
  }

  return {
    auth: {
      signIn: async ({ email, password, code, remember_browser, remembered_browser_token }) => {
        const form = new URLSearchParams({
          username: email,
          password,
          ...(code ? { code } : {}),
          ...(remember_browser ? { remember_browser: "true" } : {}),
          ...(remembered_browser_token ? { remembered_browser_token } : {}),
        });
        const answer = await request<SignInAnswer>("/auth/token", {
          method: "POST",
          body: form.toString(),
          headers: { "Content-Type": "application/x-www-form-urlencoded" },
          auth: { kind: "none" },
        });
        // The answer set the session cookie: who it belongs to is asked with it.
        const user = await me();
        return {
          user,
          recoveryCodesLeft: answer.recovery_codes_left ?? undefined,
          rememberedBrowserToken: answer.remembered_browser_token ?? undefined,
        };
      },
      me,
      signOut: () => request<void>("/auth/sign-out", { method: "POST", auth: { kind: "none" } }),
      changePassword: (payload) => request<void>("/auth/password", { method: "POST", body: json(payload) }),
      beginAuthenticatorSetUp: (password) =>
        request<AuthenticatorSetUp>("/auth/authenticator/set-up", { method: "POST", body: json({ password }) }),
      completeAuthenticatorSetUp: async (code) => {
        const answer = await request<{ recovery_codes: string[] }>("/auth/authenticator/confirm", {
          method: "POST",
          body: json({ code }),
        });
        return { recoveryCodes: answer.recovery_codes };
      },
      newRecoveryCodes: async (payload) =>
        (
          await request<{ recovery_codes: string[] }>("/auth/authenticator/recovery-codes", {
            method: "POST",
            body: json(payload),
          })
        ).recovery_codes,
      beginAuthenticatorMove: (payload) =>
        request<AuthenticatorSetUp>("/auth/authenticator/move", { method: "POST", body: json(payload) }),
      turnOffAuthenticator: (payload) =>
        request<void>("/auth/authenticator/turn-off", { method: "POST", body: json(payload) }),
      forgetRememberedBrowsers: () => request<void>("/auth/remembered-browsers", { method: "DELETE" }),
      requestPasswordReset: (email) =>
        request<void>("/auth/password-reset", { method: "POST", body: json({ email }), auth: { kind: "none" } }),
      requestUnlockLink: (email) =>
        request<void>("/auth/unlock-link", { method: "POST", body: json({ email }), auth: { kind: "none" } }),
      unlock: (token) =>
        request<void>("/auth/unlock", { method: "POST", body: json({ token }), auth: { kind: "none" } }),
      resetPassword: (payload) =>
        request<void>("/auth/password-reset/confirm", { method: "POST", body: json(payload), auth: { kind: "none" } }),
      passwordRule: () => request<PasswordRule>("/auth/password-rule", { auth: { kind: "none" } }),
    },
    hubs: {
      list: () => request<HubPublic[]>("/hubs"),
      get: (hubId) => request<HubRead>(`/hubs/${hubId}`),
      create: (payload) => request<HubPublic>("/hubs", { method: "POST", body: json(payload) }),
      myRole: (hubId) => request<MyHubRole>(`/hubs/${hubId}/my-role`),
      listMembers: (hubId) => request<HubMemberPublic[]>(`/hubs/${hubId}/members`),
      assignMember: (hubId, payload) =>
        request<HubMemberPublic>(`/hubs/${hubId}/members`, { method: "POST", body: json(payload) }),
      removeMember: (hubId, userId) =>
        request<void>(`/hubs/${hubId}/members/${userId}`, { method: "DELETE" }),
      models: (hubId) => request<HubModels>(`/hubs/${hubId}/models`),
      changeModels: (hubId, change) =>
        request<HubModels>(`/hubs/${hubId}/models`, { method: "PATCH", body: json(change) }),
      directory: () => request<HubDirectoryEntry[]>("/admin/hubs"),
      nameHubAdministrator: (hubId, userId) =>
        request<HubMembershipPublic>(`/admin/hubs/${hubId}/hub-administrator`, {
          method: "POST",
          body: json({ user_id: userId }),
        }),
      archive: (hubId) => request<HubDirectoryEntry>(`/admin/hubs/${hubId}/archive`, { method: "POST" }),
      bringBack: (hubId) => request<HubDirectoryEntry>(`/admin/hubs/${hubId}/bring-back`, { method: "POST" }),
    },
    pages: {
      list: (hubId) => request<PagePublic[]>(`/hubs/${hubId}/pages`),
      get: (hubId, pageId) => request<PagePublic>(`/hubs/${hubId}/pages/${pageId}`),
      create: (hubId, payload) =>
        request<PagePublic>(`/hubs/${hubId}/pages`, { method: "POST", body: json(payload) }),
      update: (hubId, pageId, payload) =>
        request<PagePublic>(`/hubs/${hubId}/pages/${pageId}`, { method: "PATCH", body: json(payload) }),
      remove: (hubId, pageId) => request<void>(`/hubs/${hubId}/pages/${pageId}`, { method: "DELETE" }),
      versions: (hubId, pageId) => request<PageVersionPublic[]>(`/hubs/${hubId}/pages/${pageId}/versions`),
      restoreVersion: (hubId, pageId, versionId) =>
        request<PagePublic>(`/hubs/${hubId}/pages/${pageId}/versions/${versionId}/restore`, { method: "POST" }),
      tryAgain: (hubId, pageId, versionId) =>
        request<IndexStatusPublic>(`/hubs/${hubId}/pages/${pageId}/versions/${versionId}/try-again`, { method: "POST" }),
    },
    deletedPages: {
      list: (hubId) => request<DeletedPagePublic[]>(`/hubs/${hubId}/deleted-pages`),
      get: (hubId, pageId) => request<DeletedPageRead>(`/hubs/${hubId}/deleted-pages/${pageId}`),
      restore: (hubId, pageId) =>
        request<PagePublic>(`/hubs/${hubId}/deleted-pages/${pageId}/restore`, { method: "POST" }),
    },
    needsAttention: {
      list: (hubId) => request<NeedsAttentionEntry[]>(`/hubs/${hubId}/needs-attention`),
      takeOff: (hubId, versionId) => request<void>(`/hubs/${hubId}/needs-attention/${versionId}`, { method: "DELETE" }),
      approve: (hubId, versionId) =>
        request<void>(`/hubs/${hubId}/needs-attention/${versionId}/approve`, { method: "POST" }),
      reject: (hubId, versionId, note) =>
        request<void>(`/hubs/${hubId}/needs-attention/${versionId}/reject`, { method: "POST", body: json({ note }) }),
    },
    gapReport: {
      read: (hubId) => request<Gap[]>(`/hubs/${hubId}/gap-report`),
    },
    questionRecords: {
      list: (hubId, filters = {}) => {
        const query = queryOf(filters);
        return request<QuestionRecordsPage>(`/hubs/${hubId}/question-records${query ? `?${query}` : ""}`);
      },
      export: async (hubId, format) => {
        const res = await send(`/hubs/${hubId}/question-records/export?format=${format}`);
        const named = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "");
        return { blob: await res.blob(), filename: named?.[1] ?? `question-records.${format}` };
      },
    },
    attachments: {
      upload: (hubId, pageId, file) => {
        const form = new FormData();
        form.append("file", file);
        return request<AttachmentPublic>(`/hubs/${hubId}/pages/${pageId}/attachments`, {
          method: "POST",
          body: form,
        });
      },
      list: (hubId, pageId) => request<AttachmentPublic[]>(`/hubs/${hubId}/pages/${pageId}/attachments`),
      download: async (hubId, pageId, attachmentId) => {
        const res = await send(`/hubs/${hubId}/pages/${pageId}/attachments/${attachmentId}/download`);
        return res.blob();
      },
      versions: (hubId, pageId, attachmentId) =>
        request<AttachmentVersionPublic[]>(`/hubs/${hubId}/pages/${pageId}/attachments/${attachmentId}/versions`),
      downloadVersion: async (hubId, pageId, attachmentId, versionNumber) => {
        const res = await send(
          `/hubs/${hubId}/pages/${pageId}/attachments/${attachmentId}/versions/${versionNumber}/download`
        );
        return res.blob();
      },
      tryAgain: (hubId, pageId, attachmentId, versionId) =>
        request<IndexStatusPublic>(
          `/hubs/${hubId}/pages/${pageId}/attachments/${attachmentId}/versions/${versionId}/try-again`,
          { method: "POST" }
        ),
      remove: (hubId, pageId, attachmentId) =>
        request<void>(`/hubs/${hubId}/pages/${pageId}/attachments/${attachmentId}`, { method: "DELETE" }),
    },
    users: {
      list: () => request<UserPublic[]>("/users"),
      update: (userId, payload) =>
        request<UserPublic>(`/users/${userId}`, { method: "PATCH", body: json(payload) }),
      resetAuthenticator: (userId) => request<void>(`/users/${userId}/authenticator/reset`, { method: "POST" }),
    },
    twoStepSignIn: {
      settings: () => request<TwoStepSignInSettings>("/admin/two-step-sign-in"),
      changeSettings: (settings) =>
        request<TwoStepSignInSettings>("/admin/two-step-sign-in", { method: "PUT", body: json(settings) }),
    },
    indexing: {
      overview: () => request<IndexingOverview>("/admin/indexing"),
      hurry: () => request<{ hurried: number }>("/admin/indexing/hurry", { method: "POST" }),
    },
    providers: {
      list: () => request<ProviderPublic[]>("/admin/providers"),
      switchingOff: (name) =>
        request<HubsByUse>(`/admin/providers/${encodeURIComponent(name)}/switching-off`),
      switchOff: (name) =>
        request<ProviderPublic>(`/admin/providers/${encodeURIComponent(name)}/switch-off`, { method: "POST" }),
      switchOn: (name) =>
        request<ProviderPublic>(`/admin/providers/${encodeURIComponent(name)}/switch-on`, { method: "POST" }),
      register: (provider) => request<ProviderPublic>("/admin/providers", { method: "POST", body: json(provider) }),
      change: (name, change) =>
        request<ProviderPublic>(`/admin/providers/${encodeURIComponent(name)}`, { method: "PATCH", body: json(change) }),
      remove: (name) => request<void>(`/admin/providers/${encodeURIComponent(name)}`, { method: "DELETE" }),
      addModel: (name, model) =>
        request<ModelSaved>(`/admin/providers/${encodeURIComponent(name)}/models`, { method: "POST", body: json(model) }),
      removeModel: (name, model, purpose) =>
        request<void>(`/admin/providers/${encodeURIComponent(name)}/models?${new URLSearchParams({ model, purpose })}`, {
          method: "DELETE",
        }),
      nameDefault: (purpose, model) =>
        request<ProviderPublic[]>(`/admin/default-models/${purpose}`, { method: "PUT", body: json(model) }),
      setLimit: (which, limit) =>
        request<ProviderPublic[]>(`/admin/limits/${which}`, { method: "PUT", body: json({ limit }) }),
    },
    periodOfRestoring: {
      get: () => request<PeriodOfRestoring>("/admin/period-of-restoring"),
      set: (restorableDays) =>
        request<PeriodOfRestoring>("/admin/period-of-restoring", {
          method: "PUT",
          body: json({ restorable_days: restorableDays }),
        }),
    },
    questionRecordsPeriod: {
      get: () => request<QuestionRecordsPeriod>("/admin/question-records-period"),
      set: (keptDays) =>
        request<QuestionRecordsPeriod>("/admin/question-records-period", {
          method: "PUT",
          body: json({ kept_days: keptDays }),
        }),
    },
    linkLifetimes: {
      get: () => request<LinkLifetimes>("/admin/link-lifetimes"),
      set: ({ invitation_hours, reset_link_hours }) =>
        request<LinkLifetimes>("/admin/link-lifetimes", {
          method: "PUT",
          body: json({ invitation_hours, reset_link_hours }),
        }),
    },
    sessionTimes: {
      get: () => request<SessionTimes>("/admin/sessions"),
      set: ({ idle_minutes, lifetime_hours }) =>
        request<SessionTimes>("/admin/sessions", { method: "PUT", body: json({ idle_minutes, lifetime_hours }) }),
    },
    attachmentLimits: {
      get: () => request<AttachmentLimits>("/admin/attachment-limits"),
      set: (limits) => request<AttachmentLimits>("/admin/attachment-limits", { method: "PUT", body: json(limits) }),
    },
    indexingSettings: {
      get: () => request<IndexingSettings>("/admin/indexing-settings"),
      set: (settings) =>
        request<IndexingSettings>("/admin/indexing-settings", { method: "PUT", body: json(settings) }),
    },
    assistant: {
      get: () => request<AssistantSettings>("/admin/assistant"),
      set: (settings) => request<AssistantSettings>("/admin/assistant", { method: "PUT", body: json(settings) }),
    },
    usageLimits: {
      get: () => request<UsageLimits>("/admin/usage-limits"),
      set: (limits) => request<UsageLimits>("/admin/usage-limits", { method: "PUT", body: json(limits) }),
    },
    lockout: {
      get: () => request<Lockout>("/admin/lockout"),
      set: (lockout) => request<Lockout>("/admin/lockout", { method: "PUT", body: json(lockout) }),
    },
    passwordRule: {
      get: () => request<PasswordRule>("/admin/password-rule"),
      set: (rule) => request<PasswordRule>("/admin/password-rule", { method: "PUT", body: json(rule) }),
    },
    requestLimit: {
      get: () => request<RequestLimit>("/admin/request-limit"),
      set: (limit) => request<RequestLimit>("/admin/request-limit", { method: "PUT", body: json(limit) }),
    },
    linkInterval: {
      get: () => request<LinkInterval>("/admin/link-interval"),
      set: (interval) => request<LinkInterval>("/admin/link-interval", { method: "PUT", body: json(interval) }),
    },
    mailSettings: {
      get: () => request<MailSettings>("/admin/mail"),
      set: (change) => request<MailSettings>("/admin/mail", { method: "PUT", body: json(change) }),
      sendTestMail: () => request<MailTestOutcome>("/admin/mail/test-mail", { method: "POST" }),
    },
    securityEvents: {
      list: (filters = {}) => {
        const query = queryOf(filters);
        return request<SecurityEventsPage>(`/admin/security-events${query ? `?${query}` : ""}`);
      },
    },
    usage: {
      read: (period = {}) => {
        const query = new URLSearchParams(
          Object.entries(period).filter((entry): entry is [string, string] => Boolean(entry[1]))
        ).toString();
        return request<Usage>(`/admin/usage${query ? `?${query}` : ""}`);
      },
    },
    invitations: {
      create: (payload) => request<InvitationPublic>("/invitations", { method: "POST", body: json(payload) }),
      list: () => request<InvitationListed[]>("/invitations"),
      resend: (invitationId) => request<InvitationPublic>(`/invitations/${invitationId}/resend`, { method: "POST" }),
      revoke: (invitationId) => request<void>(`/invitations/${invitationId}`, { method: "DELETE" }),
      accept: async (payload) => {
        // The answer set the session cookie, in place of any the browser had.
        await request<{ set_up_due: boolean }>("/invitations/accept", {
          method: "POST",
          body: json(payload),
          auth: { kind: "none" },
        });
        return { user: await me() };
      },
    },
    aiNotice: {
      read: () => request<AiNotice>("/ai-notice"),
      acknowledge: ({ version, kept_days }) =>
        request<AiNoticeAcknowledgment>("/ai-notice/acknowledgments", {
          method: "POST",
          body: json({ version, kept_days }),
        }),
    },
    chat: {
      limits: () => request<ChatLimits>("/chat/limits"),
      listSessions: (hubId) =>
        request<ChatSessionPublic[]>(`/chat/sessions?hub_id=${encodeURIComponent(hubId)}`),
      createSession: (payload) =>
        request<ChatSessionPublic>("/chat/sessions", { method: "POST", body: json(payload) }),
      getSession: (sessionId) => request<ChatSessionDetailPublic>(`/chat/sessions/${sessionId}`),
      renameSession: (sessionId, title) =>
        request<ChatSessionPublic>(`/chat/sessions/${sessionId}`, { method: "PATCH", body: json({ title }) }),
      deleteSession: (sessionId) => request<void>(`/chat/sessions/${sessionId}`, { method: "DELETE" }),
      sendMessage: (sessionId, payload, options) => ({
        async *[Symbol.asyncIterator]() {
          const res = await send(`/chat/sessions/${sessionId}/messages`, {
            method: "POST",
            body: json(payload),
            headers: { Accept: "text/event-stream" },
            base: "stream",
            signal: options?.signal,
          });
          yield* streamEvents(res);
        },
      }),
    },
  };
}

/**
 * The error for a failed response. Its message is `{detail}` from the body,
 * or a status-based one; `code`, `requirement` and `user` are kept when the
 * body names them.
 */
async function errorFromResponse(res: Response): Promise<ApiError> {
  let body: {
    detail?: unknown;
    code?: unknown;
    requirement?: unknown;
    user?: unknown;
    remembered_browser_days?: unknown;
    retry_at?: unknown;
    questions?: unknown;
  } = {};
  try {
    const parsed: unknown = await res.json();
    if (parsed && typeof parsed === "object") body = parsed;
  } catch {
    // Non-JSON body (proxy HTML, empty response).
  }
  const refusal: ApiRefusal = {
    code: typeof body.code === "string" ? body.code : undefined,
    requirement: typeof body.requirement === "string" ? body.requirement : undefined,
    user: namedUser(body.user),
    rememberedBrowserDays:
      typeof body.remembered_browser_days === "number" || body.remembered_browser_days === null
        ? body.remembered_browser_days
        : undefined,
    retryAt: typeof body.retry_at === "string" || body.retry_at === null ? body.retry_at : undefined,
  };
  // A refusal by a limit the client knows says its time in the person's own time zone.
  const detail = detailMessage(body.detail);
  const numbers = { questions: typeof body.questions === "number" ? body.questions : undefined };
  const message =
    limitSentence(refusal.code, refusal.retryAt, numbers) ?? detail ?? defaultMessageForStatus(res.status);
  return new ApiError(message, res.status, undefined, refusal);
}

/** The query string of a list's filters, those not given or empty left out. */
function queryOf(filters: object): string {
  return new URLSearchParams(
    Object.entries(filters)
      .filter(([, value]) => value !== undefined && value !== "")
      .map(([key, value]) => [key, String(value)])
  ).toString();
}

/** The user a refusal names, when the body carries one with an id and an address. */
function namedUser(value: unknown): DeactivatedUser | undefined {
  if (!value || typeof value !== "object") return undefined;
  const { id, email, full_name } = value as Record<string, unknown>;
  if (typeof id !== "string" || typeof email !== "string") return undefined;
  return { id, email, full_name: typeof full_name === "string" ? full_name : null };
}

function detailMessage(detail: unknown): string | null {
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : null))
      .filter((m): m is string => Boolean(m));
    if (msgs.length) return msgs.join("; ");
  }
  return null;
}

export function parseSseLine(line: string): ChatStreamEvent | null {
  if (!line.startsWith("data: ")) return null;
  const payload = line.slice(6).trim();
  if (!payload) return null;
  try {
    return JSON.parse(payload) as ChatStreamEvent;
  } catch {
    return null;
  }
}
