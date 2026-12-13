// Who wrote a chat message. The API types `role` as a plain string, so the
// user's role, the one the UI tells apart from answers, is named here rather than compared inline.

import type { ChatMessagePublic } from "@/lib/api";

type Message = Pick<ChatMessagePublic, "role"> | null | undefined;

/** The message was typed by the signed-in user. */
export function isUserMessage(message: Message): boolean {
  return message?.role === "user";
}
