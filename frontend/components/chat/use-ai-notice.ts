"use client";

import { useCallback, useEffect, useState } from "react";
import { AI_NOTICE_CHANGED, isApiError, type AiNotice } from "@/lib/api";
import { useApi } from "@/components/auth-provider";
import { useAsyncAction } from "@/components/ui/use-async-action";

export interface AiNoticeHandle {
  /** The notice once read, acknowledged or not; null while it is read or when it could not be. */
  notice: AiNotice | null;
  /** The notice while the user has not acknowledged it; null once they have, or while it is read. */
  due: AiNotice | null;
  /** Whether the user may type a question: the notice is read and acknowledged. */
  mayAsk: boolean;
  /** "I understand". */
  acknowledge: () => Promise<boolean>;
  acknowledging: boolean;
  /** Why acknowledging failed, or "". */
  error: string;
  /** Reads the notice again, as after a question refused for want of an acknowledgment of the notice as it is now. */
  reread: () => void;
}

/**
 * The AI notice of the signed-in user: read once the chat opens, and acknowledged by them. A notice that cannot be
 * read leaves the question box enabled: the server refuses the question anyway, and says why.
 */
export function useAiNotice(): AiNoticeHandle {
  const api = useApi();
  const [notice, setNotice] = useState<AiNotice | null>(null);
  const [read, setRead] = useState(false);
  const [reading, setReading] = useState(0);
  const reread = useCallback(() => setReading((n) => n + 1), []);

  useEffect(() => {
    if (!api) return;
    let current = true;
    api.aiNotice
      .read()
      .then((n) => current && setNotice(n))
      .catch(() => undefined)
      .finally(() => current && setRead(true));
    return () => {
      current = false;
    };
  }, [api, reading]);

  const action = useAsyncAction(
    useCallback(async () => {
      if (!api || !notice) return;
      try {
        await api.aiNotice.acknowledge(notice);
      } catch (err) {
        // Changed since it was shown: the notice as it is now takes its place, to be acknowledged in turn.
        if (isApiError(err) && err.code === AI_NOTICE_CHANGED) reread();
        throw err;
      }
      setNotice((n) => n && { ...n, acknowledged: true });
    }, [api, notice, reread]),
    { fallback: "Could not record that you read the notice." }
  );

  const due = notice && !notice.acknowledged ? notice : null;
  return {
    notice,
    due,
    mayAsk: read && !due,
    acknowledge: action.run,
    acknowledging: action.pending,
    error: action.error,
    reread,
  };
}
