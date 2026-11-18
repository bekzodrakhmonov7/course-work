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
  type PasswordResetPayload,
  type SignInResult,
  type UserPublic,
} from "@/lib/api";

interface AuthContextValue {
  user: UserPublic | null;
  isLoading: boolean;
  /**
   * `code` is the code from the user's authenticator, or a recovery code in its place, sent once
   * sign-in has asked for it. After a recovery code the result says how many are left.
   * `rememberBrowser` asks that this browser not be asked for a code for a time; the token that marks
   * it is kept here per address and sent with every sign-in for that address.
   */
  signIn: (email: string, password: string, code?: string, rememberBrowser?: boolean) => Promise<SignInResult>;
  /**
   * Replaces the session with the one whose token the API just gave: the ordinary session that follows
   * a set-up session. A reload opens it from then on; the user shown here stays until `refreshUser`.
   */
  startSession: (token: string) => void;
  /** Loads the signed-in user again, after something about them changed. */
  refreshUser: () => Promise<void>;
  /**
   * Accepts an invitation and signs the new user in. Works signed out, and
   * replaces the session of whoever was signed in in this browser.
   */
  acceptInvitation: (payload: InvitationAcceptPayload) => Promise<UserPublic>;
  /** Asks for a reset link to be emailed to the address. Works signed out; says nothing about the address. */
  requestPasswordReset: (email: string) => Promise<void>;
  /** Asks for an unlock link to be emailed to the address typed to sign in. Says nothing about the address. */
  requestUnlockLink: (email: string) => Promise<void>;
  /** Uses an unlock link: the lockout ends. Works signed out or in, and leaves the session as it is. */
  unlock: (token: string) => Promise<void>;
  /** Sets a new password with the token of a reset link. Works signed out or in, and leaves the session as it is. */
  resetPassword: (payload: PasswordResetPayload) => Promise<void>;
  signOut: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);
const ApiContext = createContext<ApiClient | null>(null);

const TOKEN_KEY = "course_work_token";
// The token of a remembered browser, per user address. Signing out leaves it.
const rememberedBrowserKey = (email: string) => `course_work_remembered_browser:${email.toLowerCase()}`;

function readStoredToken(key = TOKEN_KEY): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStoredToken(token: string | null, key = TOKEN_KEY): void {
  try {
    if (token) localStorage.setItem(key, token);
    else localStorage.removeItem(key);
  } catch {
    // Storage unavailable (private mode); the session just won't persist.
  }
}

export function AuthProvider({ children, client }: { children: ReactNode; client?: ApiClient }) {
  const tokenRef = useRef<string | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<UserPublic | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const clearSession = useCallback(() => {
    tokenRef.current = null;
    writeStoredToken(null);
    setToken(null);
    setUser(null);
  }, []);

  const api = useMemo<ApiClient>(
    () =>
      client ??
      createApiClient({
        getToken: () => tokenRef.current,
        onUnauthorized: clearSession,
        // SSE must reach the backend directly: the Next.js dev proxy buffers streams.
        streamBaseUrl: process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000",
      }),
    [client, clearSession]
  );

  const startSession = useCallback((newToken: string) => {
    tokenRef.current = newToken;
    writeStoredToken(newToken);
    setToken(newToken);
  }, []);

  const setSession = useCallback(
    (newToken: string, newUser: UserPublic) => {
      startSession(newToken);
      setUser(newUser);
    },
    [startSession]
  );

  useEffect(() => {
    const stored = readStoredToken();
    if (!stored) {
      setIsLoading(false);
      return;
    }
    api.auth
      .me(stored)
      .then((u) => setSession(stored, u))
      .catch(() => clearSession())
      .finally(() => setIsLoading(false));
  }, [api, setSession, clearSession]);

  const signIn = useCallback(
    async (email: string, password: string, code?: string, rememberBrowser = false) => {
      const key = rememberedBrowserKey(email);
      const result = await api.auth.signIn(email, password, code, {
        remember: rememberBrowser,
        token: readStoredToken(key) ?? undefined,
      });
      if (result.rememberedBrowserToken) writeStoredToken(result.rememberedBrowserToken, key);
      setSession(result.token, result.user);
      return result;
    },
    [api, setSession]
  );

  const refreshUser = useCallback(async () => {
    if (tokenRef.current) setUser(await api.auth.me(tokenRef.current));
  }, [api]);

  const acceptInvitation = useCallback(
    async (payload: InvitationAcceptPayload) => {
      const result = await api.invitations.accept(payload);
      setSession(result.token, result.user);
      return result.user;
    },
    [api, setSession]
  );

  const requestPasswordReset = useCallback((email: string) => api.auth.requestPasswordReset(email), [api]);

  const requestUnlockLink = useCallback((email: string) => api.auth.requestUnlockLink(email), [api]);

  const unlock = useCallback((token: string) => api.auth.unlock(token), [api]);

  const resetPassword = useCallback((payload: PasswordResetPayload) => api.auth.resetPassword(payload), [api]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isLoading,
      signIn,
      startSession,
      refreshUser,
      acceptInvitation,
      requestPasswordReset,
      requestUnlockLink,
      unlock,
      resetPassword,
      signOut: clearSession,
    }),
    [user, isLoading, signIn, startSession, refreshUser, acceptInvitation, requestPasswordReset, requestUnlockLink, unlock, resetPassword, clearSession]
  );

  return (
    <AuthContext.Provider value={value}>
      <ApiContext.Provider value={token ? api : null}>{children}</ApiContext.Provider>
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
