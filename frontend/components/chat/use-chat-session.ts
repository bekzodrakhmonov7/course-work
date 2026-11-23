"use client";

import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { describeError, type ChatMessagePublic, type ChatSessionPublic, type ProviderLocation } from "@/lib/api";
import { useApi } from "@/components/auth-provider";
import { useChatSessions } from "@/components/shell";
import { applyChatEvent, initialChatState, isBusy, type ChatStatus } from "./chat-session";

export interface UseChatSessionOptions {
  /**
   * Called once when the first send created the session. The caller owns the
   * URL, so it decides how `?session=` follows; the sidebar is told here.
   */
  onSessionCreated?: (session: ChatSessionPublic) => void;
  /** Called with the error when a send fails; the error is also shown as `error`. */
  onSendFailed?: (err: unknown) => void;
}

export interface ChatSessionHandle {
  /** The session shown: the one from the URL, or the one the first send created. */
  sessionId: string | null;
  messages: ChatMessagePublic[];
  status: ChatStatus;
  /** Id of the answer still arriving, or null. */
  streamingId: string | null;
  error: string | null;
  /** Where the question went, said with an error that left no partial answer to label. */
  errorLocation: ProviderLocation | null;
  /**
   * Sends the user's message and streams the answer in. Ignored while loading or streaming. Resolves `false` when the
   * message was not sent or its sending failed, `true` otherwise.
   */
  send: (content: string) => Promise<boolean>;
}

let localSeq = 0;

/**
 * Owns the messages of one chat session: loads them when
 * `sessionId` changes, creates the session on the first send when there is
 * none, and drives the stream through `applyChatEvent`. Switching sessions
 * or unmounting aborts a stream still in flight, silently.
 */
export function useChatSession(
  sessionId: string | null,
  hubId: string,
  options: UseChatSessionOptions = {}
): ChatSessionHandle {
  const api = useApi();
  const chatSessions = useChatSessions();
  const [state, dispatch] = useReducer(applyChatEvent, initialChatState);
  const [activeId, setActiveId] = useState<string | null>(sessionId);
  // Refs let `send` see the latest values without being recreated per token.
  const activeRef = useRef<string | null>(null);
  const statusRef = useRef(state.status);
  statusRef.current = state.status;
  const onCreatedRef = useRef(options.onSessionCreated);
  onCreatedRef.current = options.onSessionCreated;
  const onFailedRef = useRef(options.onSendFailed);
  onFailedRef.current = options.onSendFailed;
  const abortRef = useRef<AbortController | null>(null);
  const loadTicketRef = useRef(0);

  // Follow `sessionId`. A session this hook created is already active, so the
  // URL catching up with it is not a switch.
  useEffect(() => {
    if (!api) return;
    const target = sessionId ?? null;
    if (target === activeRef.current) return;
    abortRef.current?.abort();
    activeRef.current = target;
    setActiveId(target);
    const ticket = ++loadTicketRef.current;
    if (!target) {
      dispatch({ type: "reset" });
      return;
    }
    dispatch({ type: "load" });
    api.chat
      .getSession(target)
      .then((detail) => {
        if (loadTicketRef.current !== ticket) return;
        dispatch({ type: "loaded", messages: detail.messages });
      })
      .catch((err: unknown) => {
        if (loadTicketRef.current !== ticket) return;
        dispatch({ type: "failed", error: describeError(err, "Failed to load chat session") });
      });
  }, [api, sessionId]);

  useEffect(() => () => abortRef.current?.abort(), []);

  const send = useCallback(
    async (content: string): Promise<boolean> => {
      content = content.trim();
      if (!api || !content || isBusy(statusRef.current)) return false;
      // The reducer refuses this submit under the same condition; mirror it here
      // at once so a second send in the same tick is refused before the render.
      statusRef.current = "streaming";
      const controller = new AbortController();
      abortRef.current = controller;
      dispatch({ type: "submit", content, id: `local-${++localSeq}`, at: new Date().toISOString() });
      try {
        let target = activeRef.current;
        if (!target) {
          const session = await api.chat.createSession({ title: content.slice(0, 100), hub_id: hubId });
          // The session exists on the server either way, so the sidebar learns of
          // it even if the user has already moved on; only the URL follows a live send.
          chatSessions.add(session);
          if (controller.signal.aborted) return true;
          activeRef.current = session.id;
          setActiveId(session.id);
          onCreatedRef.current?.(session);
          target = session.id;
        }
        for await (const event of api.chat.sendMessage(target, { content }, { signal: controller.signal })) {
          if (controller.signal.aborted) return true;
          dispatch(event);
        }
        return true;
      } catch (err) {
        if (controller.signal.aborted) return true;
        dispatch({ type: "failed", error: describeError(err, "Failed to send message") });
        onFailedRef.current?.(err);
        return false;
      }
    },
    [api, hubId, chatSessions]
  );

  return { sessionId: activeId, messages: state.messages, status: state.status, streamingId: state.streamingId, error: state.error, errorLocation: state.errorLocation, send };
}
