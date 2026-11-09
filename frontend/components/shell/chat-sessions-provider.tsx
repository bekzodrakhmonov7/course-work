"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useApi } from "@/components/auth-provider";
import type { ChatSessionPublic } from "@/lib/api";

export interface ChatSessionsState {
  /** Sessions in the current scope: one hub's, or the global ones when no hub is active. */
  sessions: ChatSessionPublic[];
  status: "loading" | "ready" | "error";
  /** Show a session the chat panel just created, at the top. */
  add: (session: ChatSessionPublic) => void;
  /** Delete a session on the server and drop it from the list. */
  remove: (sessionId: string) => Promise<void>;
  refresh: () => Promise<void>;
}

const ChatSessionsContext = createContext<ChatSessionsState | null>(null);

/**
 * The list of chat sessions the sidebar shows. Reloads whenever the scope
 * (`hubId`) changes. The conversation inside a session is the chat panel's.
 */
export function ChatSessionsProvider({ hubId, children }: { hubId: string | null; children: ReactNode }) {
  const api = useApi();
  const [sessions, setSessions] = useState<ChatSessionPublic[]>([]);
  const [status, setStatus] = useState<ChatSessionsState["status"]>("loading");
  const ticketRef = useRef(0);

  const refresh = useCallback(async () => {
    if (!api) return;
    const ticket = ++ticketRef.current;
    setStatus("loading");
    try {
      const list = await api.chat.listSessions(hubId ?? undefined);
      if (ticketRef.current !== ticket) return;
      setSessions(list);
      setStatus("ready");
    } catch {
      if (ticketRef.current !== ticket) return;
      setSessions([]);
      setStatus("error");
    }
  }, [api, hubId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const add = useCallback((session: ChatSessionPublic) => {
    setSessions((prev) => [session, ...prev.filter((s) => s.id !== session.id)]);
  }, []);

  const remove = useCallback(
    async (sessionId: string) => {
      if (!api) return;
      await api.chat.deleteSession(sessionId);
      setSessions((prev) => prev.filter((s) => s.id !== sessionId));
    },
    [api]
  );

  const value = useMemo<ChatSessionsState>(
    () => ({ sessions, status, add, remove, refresh }),
    [sessions, status, add, remove, refresh]
  );
  return <ChatSessionsContext.Provider value={value}>{children}</ChatSessionsContext.Provider>;
}

export function useChatSessions(): ChatSessionsState {
  const ctx = useContext(ChatSessionsContext);
  if (!ctx) throw new Error("useChatSessions must be used within ChatSessionsProvider");
  return ctx;
}
