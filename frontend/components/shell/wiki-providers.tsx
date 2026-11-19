"use client";

import type { ReactNode } from "react";
import { useParams } from "next/navigation";
import { HubListProvider } from "./hub-list-provider";
import { HubProvider } from "./hub-provider";
import { ChatSessionsProvider } from "./chat-sessions-provider";
import { NeedsAttentionProvider } from "./needs-attention-provider";

/**
 * Shell-level state, in one place so the nesting order is fixed. The active
 * hub comes from the `[hubId]` segment below this layout; parent layouts see
 * their children's dynamic params.
 */
export function WikiProviders({ children }: { children: ReactNode }) {
  const params = useParams<{ hubId?: string }>();
  const hubId = params?.hubId ?? null;
  return (
    <HubListProvider>
      <HubProvider hubId={hubId}>
        <NeedsAttentionProvider>
          <ChatSessionsProvider hubId={hubId}>{children}</ChatSessionsProvider>
        </NeedsAttentionProvider>
      </HubProvider>
    </HubListProvider>
  );
}
