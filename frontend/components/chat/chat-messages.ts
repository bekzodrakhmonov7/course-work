// Who wrote a chat message. The API types `role` as a plain string, so the
// two values the UI distinguishes are named here rather than compared inline.

import type { ChatMessagePublic } from "@/lib/api";

type Message = Pick<ChatMessagePublic, "role"> | null | undefined;

/** The message was typed by the signed-in user. */
export function isUserMessage(message: Message): boolean {
  return message?.role === "user";
}

/** The message is an answer: the assistant's reply to a user message. */
export function isAnswer(message: Message): boolean {
  return message?.role === "assistant";
}
