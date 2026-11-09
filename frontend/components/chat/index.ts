/**
 * Chat module: one chat session's conversation with the assistant.
 *
 * - `applyChatEvent` is the pure reducer over stream events and local events;
 *   `initialChatState` is where every session starts.
 * - `useChatSession` owns one session: loading its messages, creating it on
 *   the first send, streaming the answer in, aborting on switch or unmount.
 * - `SourceLinks` renders the sources an answer cited.
 * - `isUserMessage` / `isAnswer` name the two kinds of message the UI tells apart.
 */
export { applyChatEvent, initialChatState, answerIdFor } from "./chat-session";
export type { ChatEvent, ChatSessionState, ChatStatus, LocalChatEvent } from "./chat-session";
export { useChatSession } from "./use-chat-session";
export type { ChatSessionHandle, UseChatSessionOptions } from "./use-chat-session";
export { SourceLinks } from "./source-links";
export { isAnswer, isUserMessage } from "./chat-messages";
