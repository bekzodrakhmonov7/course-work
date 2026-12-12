"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  createApiClient,
  type ApiClient,
  type InvitationAcceptPayload,
  type Me,
  type PasswordResetPayload,
  type PasswordRule,
  type SignInPayload,
  type SignInResult,
} from "@/lib/api";
import { builtApiAddress } from "@/lib/api/address";
import { ApiError } from "@/lib/api/errors";

interface AuthContextValue {
  user: Me | null;
  isLoading: boolean;
  /**
   * `code` is the code from the user's authenticator, or a recovery code in its place, sent once
   * sign-in has asked for it. After a recovery code the result says how many are left.
   * `remember_browser` asks that this browser not be asked for a code for a time; the token that marks
   * it is kept here per address and sent with every sign-in for that address.
   */
  signIn: (
    payload: Omit<SignInPayload, "remembered_browser_token">,
  ) => Promise<SignInResult>;
  /** Loads the signed-in user again, after something about them changed. */
  refreshUser: () => Promise<void>;
  /**
   * Accepts an invitation and signs the new user in. Works signed out, and
   * replaces the session of whoever was signed in in this browser.
   */
  acceptInvitation: (payload: InvitationAcceptPayload) => Promise<Me>;
  /** Asks for a reset link to be emailed to the address. Works signed out; says nothing about the address. */
  requestPasswordReset: (email: string) => Promise<void>;
  /** Asks for an unlock link to be emailed to the address typed to sign in. Says nothing about the address. */
  requestUnlockLink: (email: string) => Promise<void>;
  /** Uses an unlock link: the lockout ends. Works signed out or in, and leaves the session as it is. */
  unlock: (token: string) => Promise<void>;
  /** Sets a new password with the token of a reset link. Works signed out or in; every session of the link's user ends. */
  resetPassword: (payload: PasswordResetPayload) => Promise<void>;
  /** The shortest and the longest password that may be set now. Works signed out. */
  passwordRule: () => Promise<PasswordRule>;
  /** Ends the session on the server, then here; here also when the server could not be reached. */
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);
const ApiContext = createContext<ApiClient | null>(null);

// Where the prototype kept its session token. The session is a cookie now; a token left here is removed.
const LEFTOVER_TOKEN_KEY = "course_work_token";
// The token of a remembered browser, per user address. Signing out leaves it.
const rememberedBrowserKey = (email: string) =>
  `course_work_remembered_browser:${email.toLowerCase()}`;

function readStoredToken(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStoredToken(token: string | null, key: string): void {
  try {
    if (token) localStorage.setItem(key, token);
    else localStorage.removeItem(key);
  } catch {
    // Storage unavailable (private mode): nothing is kept.
  }
}

export function AuthProvider({
  children,
  client,
}: {
  children: ReactNode;
  client?: ApiClient;
}) {
  const [user, setUser] = useState<Me | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const clearSession = useCallback(() => setUser(null), []);

  // A 401 may come from a request that left with a cookie the server has since replaced (a password change, set-up
  // completed): the browser's current cookie is asked once before the user is shown signed out.
  const apiRef = useRef<ApiClient | null>(null);
  const rechecking = useRef(false);
  const recheckSession = useCallback(() => {
    if (rechecking.current || !apiRef.current) return;
    rechecking.current = true;
    apiRef.current.auth
      .me()
      .then(setUser, clearSession)
      .finally(() => {
        rechecking.current = false;
      });
  }, [clearSession]);

  const api = useMemo<ApiClient>(
    () =>
      client ??
      createApiClient({
        onUnauthorized: recheckSession,
        // Streamed answers go to the API's address itself: in development the proxy of Next.js holds a stream back,
        // and deployed the address is the relative /api, which the reverse proxy passes on unbuffered.
        streamBaseUrl: builtApiAddress,
      }),
    [client, recheckSession],
  );
  apiRef.current = api;

  // Whether the browser has a session is known only to the server: its cookie is out of reach of scripts.
  useEffect(() => {
    writeStoredToken(null, LEFTOVER_TOKEN_KEY);
    let current = true;
    api.auth
      .me()
      .then((u) => current && setUser(u))
      .catch(() => current && clearSession())
      .finally(() => current && setIsLoading(false));
    return () => {
      current = false;
    };
  }, [api, clearSession]);

  const signIn = useCallback(
    async (payload: Omit<SignInPayload, "remembered_browser_token">) => {
      const key = rememberedBrowserKey(payload.email);
      const result = await api.auth.signIn({
        ...payload,
        remembered_browser_token: readStoredToken(key) ?? undefined,
      });
      if (result.rememberedBrowserToken)
        writeStoredToken(result.rememberedBrowserToken, key);
      setUser(result.user);
      return result;
    },
    [api],
  );

  const refreshUser = useCallback(async () => {
    setUser(await api.auth.me());
  }, [api]);

  const acceptInvitation = useCallback(
    async (payload: InvitationAcceptPayload) => {
      const result = await api.invitations.accept(payload);
      setUser(result.user);
      return result.user;
    },
    [api],
  );

  const requestPasswordReset = useCallback(
    (email: string) => api.auth.requestPasswordReset(email),
    [api],
  );

  const requestUnlockLink = useCallback(
    (email: string) => api.auth.requestUnlockLink(email),
    [api],
  );

  const unlock = useCallback((token: string) => api.auth.unlock(token), [api]);

  // A reset ends every session of the user, this browser's too when they are signed in here: whether one is left is
  // asked of the server.
  const resetPassword = useCallback(
    async (payload: PasswordResetPayload) => {
      await api.auth.resetPassword(payload);
      if (user) await api.auth.me().then(setUser, clearSession);
    },
    [api, user, clearSession],
  );

  const passwordRule = useCallback(() => api.auth.passwordRule(), [api]);

  // Shown signed out only once the server has ended the session (or had none): otherwise it would go on for whoever
  // opens this browser next. Any other failure is thrown, and the user stays signed in to try again.
  const signOut = useCallback(async () => {
    try {
      await api.auth.signOut();
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) throw error;
    }
    clearSession();
  }, [api, clearSession]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isLoading,
      signIn,
      refreshUser,
      acceptInvitation,
      requestPasswordReset,
      requestUnlockLink,
      unlock,
      resetPassword,
      passwordRule,
      signOut,
    }),
    [
      user,
      isLoading,
      signIn,
      refreshUser,
      acceptInvitation,
      requestPasswordReset,
      requestUnlockLink,
      unlock,
      resetPassword,
      passwordRule,
      signOut,
    ],
  );

  return (
    <AuthContext.Provider value={value}>
      <ApiContext.Provider value={user ? api : null}>
        {children}
      </ApiContext.Provider>
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}

/** The authenticated API client, or null until a session exists. */
export function useApi(): ApiClient | null {
  return useContext(ApiContext);
}
