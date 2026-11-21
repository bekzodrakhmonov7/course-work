"use client";

import { useCallback, useEffect, useState } from "react";
import type { AiNotice } from "@/lib/api";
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
}

/**
 * The AI notice of the signed-in user: read once the chat opens, and acknowledged by them. A notice that cannot be
 * read leaves the question box enabled: the server refuses the question anyway, and says why.
 */
export function useAiNotice(): AiNoticeHandle {
  const api = useApi();
  const [notice, setNotice] = useState<AiNotice | null>(null);
  const [read, setRead] = useState(false);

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
  }, [api]);

  const action = useAsyncAction(
    useCallback(async () => {
      if (!api) return;
      await api.aiNotice.acknowledge();
      setNotice((n) => n && { ...n, acknowledged: true });
    }, [api]),
    { fallback: "Could not record that you read the notice." }
  );

  const due = notice && !notice.acknowledged ? notice : null;
  return { notice, due, mayAsk: read && !due, acknowledge: action.run, acknowledging: action.pending, error: action.error };
}
