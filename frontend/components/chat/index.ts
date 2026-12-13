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
 * - `useAiNotice` reads and acknowledges the user's AI notice; `AiNoticeCard` shows it in the conversation while it
 *   is due, and `AiNoticeModal` reopens it read only from "Details".
 * - `isUserMessage` tells the user's messages from answers.
 */
export { applyChatEvent, initialChatState, isBusy } from "./chat-session";
export type { ChatEvent, ChatSessionState, ChatStatus, LocalChatEvent } from "./chat-session";
export { useChatSession } from "./use-chat-session";
export type { ChatSessionHandle, UseChatSessionOptions } from "./use-chat-session";
export { ChatScreen } from "./chat-screen";
export { ChatPanel } from "./chat-panel";
export type { ChatPanelProps } from "./chat-panel";
export { SourceLinks } from "./source-links";
export { isUserMessage } from "./chat-messages";
export { useAiNotice } from "./use-ai-notice";
export type { AiNoticeHandle } from "./use-ai-notice";
export { AiNoticeCard, AiNoticeModal } from "./ai-notice";
