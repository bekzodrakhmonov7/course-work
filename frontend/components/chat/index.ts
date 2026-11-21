/**
 * Chat module: the messages of one chat session and the answers streaming into it.
 *
 * - `applyChatEvent` is the pure reducer over stream events and local events;
 *   `initialChatState` is where every session starts.
 * - `useChatSession` owns one session: loading its messages, creating it on
 *   the first send, streaming the answer in, aborting on switch or unmount.
 * - `ChatScreen` is the chat page for both routes; `ChatPanel` is the
 *   presentational message list and input it renders.
 * - `SourceLinks` renders the sources an answer cited.
 * - `useAiNotice` reads and acknowledges the user's AI notice; `AiNoticePanel` shows it over the question box.
 * - `isUserMessage` / `isAnswer` name the two kinds of message the UI tells apart.
 */
export { applyChatEvent, initialChatState, isBusy } from "./chat-session";
export type { ChatEvent, ChatSessionState, ChatStatus, LocalChatEvent } from "./chat-session";
export { useChatSession } from "./use-chat-session";
export type { ChatSessionHandle, UseChatSessionOptions } from "./use-chat-session";
export { ChatScreen } from "./chat-screen";
export { ChatPanel } from "./chat-panel";
export type { ChatPanelProps } from "./chat-panel";
export { SourceLinks } from "./source-links";
export { isAnswer, isUserMessage } from "./chat-messages";
export { useAiNotice } from "./use-ai-notice";
export type { AiNoticeHandle } from "./use-ai-notice";
export { AiNoticePanel } from "./ai-notice";
