"use client";

import { useEffect, useState } from "react";
import { useApi } from "@/components/auth-provider";

/**
 * The longest question the installation sets, read once the chat opens; null while it is read or when it could not
 * be. Until then the question box blocks nothing: the server refuses a question too long anyway, and says why.
 */
export function useQuestionMaxChars(): number | null {
  const api = useApi();
  const [longest, setLongest] = useState<number | null>(null);

  useEffect(() => {
    if (!api) return;
    let current = true;
    api.chat
      .limits()
      .then((limits) => current && setLongest(limits.question_max_chars))
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, [api]);

  return longest;
}
