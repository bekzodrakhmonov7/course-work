"use client";

import { useState } from "react";
import { useApiClient } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Table, Thead, Tbody, Tr, Th, Td } from "@/components/ui/table";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { useResource } from "@/components/ui/use-resource";
import type { GlobalRole, InvitationListed } from "@/lib/api";
import { displayName, parseApiDate } from "@/lib/utils";

const ROLE_LABELS: Record<GlobalRole, string> = { user: "User", admin: "Admin" };

/** The 72 hours of an invitation are counted to the minute, so the expiry shows its time as well. */
function formatExpiry(iso: string): string {
  return parseApiDate(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/**
 * The invitations that still need a system administrator's attention: pending
 * and expired ones, each of which can be sent again or revoked. Accepted and
 * revoked invitations are not in the list, and the section is absent while the
 * list is empty.
 *
 * `version` is the page's count of invitations sent from elsewhere on it (the
 * invite dialog): a new value loads the list again.
 */
export function InvitationList({ version = 0 }: { version?: number }) {
  const api = useApiClient();
  const invitations = useResource((client) => client.invitations.list(), [version], {
    fallback: "Failed to load invitations",
  });
  // What the last action did, said in a sentence. The link itself is never shown: it travels only by email.
  const [notice, setNotice] = useState("");

  const resend = useAsyncAction(
    async (invitation: InvitationListed) => {
      setNotice("");
      revoke.reset();
      await api.invitations.resend(invitation.id);
      setNotice(`Invitation sent again to ${invitation.email}. The link sent before no longer works.`);
      await invitations.reload();
    },
    { fallback: "Failed to send the invitation again" }
  );
  const revoke = useAsyncAction(
    async (invitation: InvitationListed) => {
      setNotice("");
      resend.reset();
      await api.invitations.revoke(invitation.id);
      setNotice(`Invitation to ${invitation.email} revoked. Its link no longer works.`);
      await invitations.reload();
    },
    { fallback: "Failed to revoke the invitation" }
  );
  const busy = resend.pending || revoke.pending;
  const error = resend.error || revoke.error;

  if (invitations.status === "loading") return null;
  const rows = invitations.status === "ready" ? invitations.data : [];
  if (invitations.status === "ready" && rows.length === 0 && !notice && !error) return null;

  return (
    <section aria-labelledby="invitations-heading" className="mt-10">
      <div className="mb-4">
        <h2 id="invitations-heading" className="text-lg font-semibold text-[#0B1C30]">
          Invitations
        </h2>
        <p className="mt-1 text-[13px] text-[#737686]">
          People who were invited and have not accepted yet. Sending an invitation again emails a new link, good for 72
          hours, and the link sent before stops working.
        </p>
      </div>

      {notice && (
        <p
          role="status"
          className="mb-4 rounded-lg border border-[#C3C6D7] bg-[#EFF4FF] px-4 py-3 text-[13px] text-[#0B1C30]"
        >
          {notice}
        </p>
      )}
      {error && (
        <div className="mb-4">
          <ErrorBanner message={error} />
        </div>
      )}

      {invitations.status === "error" ? (
        <ErrorBanner message={invitations.error.message} />
      ) : (
        rows.length > 0 && (
          <Table>
            <Thead>
              <Tr>
                <Th>Email</Th>
                <Th>Global role</Th>
                <Th>Sent by</Th>
                <Th>Status</Th>
                <Th>Expiry</Th>
                <Th className="text-right">Action</Th>
              </Tr>
            </Thead>
            <Tbody>
              {rows.map((invitation) => (
                <Tr key={invitation.id}>
                  <Td>
                    <span className="text-sm font-medium text-[#0B1C30]">{invitation.email}</span>
                  </Td>
                  <Td className="text-[#434655]">{ROLE_LABELS[invitation.role]}</Td>
                  <Td className="text-[#434655]">{displayName(invitation.invited_by)}</Td>
                  <Td>
                    <span
                      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[12px] font-semibold ${
                        invitation.expired ? "bg-[#FFDAD6] text-[#BA1A1A]" : "bg-[#DBE1FF] text-[#2563EB]"
                      }`}
                    >
                      {invitation.expired ? "Expired" : "Pending"}
                    </span>
                  </Td>
                  <Td className="text-[#737686]">
                    <time dateTime={invitation.expires_at}>{formatExpiry(invitation.expires_at)}</time>
                  </Td>
                  <Td className="text-right">
                    <div className="flex justify-end gap-2">
                      <Button variant="secondary" size="sm" disabled={busy} onClick={() => resend.run(invitation)}>
                        Send again
                      </Button>
                      <Button variant="destructive" size="sm" disabled={busy} onClick={() => revoke.run(invitation)}>
                        Revoke
                      </Button>
                    </div>
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )
      )}
    </section>
  );
}
