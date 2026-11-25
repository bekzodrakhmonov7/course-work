"use client";

import { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { useRequireAccess, WikiTopbar } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Table, Tbody, Td, Th, Thead, Tr } from "@/components/ui/table";
import { useResource } from "@/components/ui/use-resource";
import type {
  SecurityEventFilters,
  SecurityEventObject,
  SecurityEventOutcome,
  SecurityEventPublic,
  SecurityEventType,
} from "@/lib/api";
import { howMany } from "@/lib/deleted-pages";
import { canSeeAdminArea } from "@/lib/permissions";
import { displayName, parseApiDate } from "@/lib/utils";

const TYPES: Record<SecurityEventType, string> = {
  provider_switched_off: "Provider switched off",
  provider_switched_on: "Provider switched on",
  provider_error: "Provider error",
  sign_in_succeeded: "Signed in",
  sign_in_failed: "Sign-in failed",
  lockout_started: "Lockout started",
  unlock_link_sent: "Unlock link sent",
  unlock_link_used: "Unlock link used",
  authenticator_set_up: "Authenticator set up",
  authenticator_moved: "Authenticator moved",
  authenticator_turned_off: "Authenticator turned off",
  authenticator_reset: "Authenticator reset",
  recovery_code_used: "Recovery code used",
  recovery_codes_renewed: "New recovery codes",
  remembered_browsers_forgotten: "Remembered browsers forgotten",
  two_step_sign_in_requirement_set: "Two-step sign-in requirement set",
  remembered_browsers_period_set: "Period of remembered browsers set",
  invitation_sent: "Invitation sent",
  invitation_resent: "Invitation sent again",
  invitation_revoked: "Invitation revoked",
  invitation_accepted: "Invitation accepted",
  password_reset_link_sent: "Reset link sent",
  password_reset: "Password reset",
  password_changed: "Password changed",
  account_changed: "Account changed",
  account_pseudonymised: "Account pseudonymised",
  personal_data_exported: "Personal data exported",
  global_role_changed: "Global role changed",
  hub_created: "Hub created",
  hub_archived: "Hub archived",
  hub_brought_back: "Hub brought back",
  hub_role_given: "Hub role given",
  member_removed: "Member removed",
  hub_model_changed: "Hub model changed",
  hub_access_refused: "Access refused in a hub",
  access_refused: "Access refused",
  content_flagged: "Content flagged",
  held_version_approved: "Held version approved",
  held_version_rejected: "Held version rejected",
  restoring_period_set: "Period of restoring set",
  question_records_period_set: "Period of question records set",
  link_lifetimes_set: "Link lifetimes set",
  question_records_viewed: "Question records viewed",
  question_records_exported: "Question records exported",
  gap_report_viewed: "Gap report viewed",
  security_events_viewed: "Security events viewed",
  usage_viewed: "Usage viewed",
  attachment_downloaded: "Attachment downloaded",
  limit_refused: "Refused by a limit",
};
const OUTCOMES: Record<SecurityEventOutcome, string> = {
  success: "Success",
  failure: "Failure",
  refused: "Refused",
};
const OBJECTS: Record<SecurityEventObject, string> = { provider: "Provider", hub: "Hub", user: "User", invitation: "Invitation", page_version: "Page version", attachment_version: "Attachment version", page: "Page", attachment: "Attachment", chat_session: "Chat session" };

/** The start of a local day, as the server reads a moment; the day after it for the end of a period. */
const startOf = (day: string, daysLater = 0) => {
  const start = new Date(`${day}T00:00`);
  start.setDate(start.getDate() + daysLater);
  return start.toISOString();
};

/**
 * The security events, for system administrators: newest first, 50 a page, filtered by type, hub, person, outcome and
 * period. Who, what, the hub, how it ended, from which address and when; never text a user wrote.
 */
export default function SecurityEventsPage() {
  const { user } = useAuth();
  const allowed = useRequireAccess(canSeeAdminArea(user), "/dashboard");
  const [type, setType] = useState("");
  const [hubId, setHubId] = useState("");
  const [actorId, setActorId] = useState("");
  const [outcome, setOutcome] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);

  const filters: SecurityEventFilters = {
    type: (type || undefined) as SecurityEventType | undefined,
    hub_id: hubId || undefined,
    actor_id: actorId || undefined,
    outcome: (outcome || undefined) as SecurityEventOutcome | undefined,
    from: from ? startOf(from) : undefined,
    to: to ? startOf(to, 1) : undefined,
    page,
  };
  const eventsRes = useResource((api) => api.securityEvents.list(filters), [type, hubId, actorId, outcome, from, to, page], {
    fallback: "Failed to load the security events",
    enabled: allowed,
  });
  const choicesRes = useResource((api) => Promise.all([api.hubs.directory(), api.users.list()]), [], {
    fallback: "Failed to load the hubs and people",
    enabled: allowed,
  });
  if (!allowed) return null;

  /** A filter's setter that also goes back to the first page. */
  const filter = (set: (value: string) => void) => (value: string) => {
    set(value);
    setPage(1);
  };
  const [hubs, users] = choicesRes.data ?? [[], []];

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Administration", href: "/admin/users" },
          { label: "Security events" },
        ]}
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-6xl">
          <div className="mb-6">
            <h1 className="text-xl font-semibold text-fg">Security events</h1>
            <p className="mt-1 text-sm text-fg-muted">
              Who did what, how it ended, from which address and when. Events are kept and never changed.
            </p>
          </div>

          <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-6">
            <Select
              label="Type"
              options={[{ value: "", label: "All types" }, ...Object.entries(TYPES).map(([value, label]) => ({ value, label }))]}
              value={type}
              onChange={(e) => filter(setType)(e.target.value)}
            />
            <Select
              label="Hub"
              options={[{ value: "", label: "All hubs" }, ...hubs.map((h) => ({ value: h.id, label: h.name }))]}
              value={hubId}
              onChange={(e) => filter(setHubId)(e.target.value)}
            />
            <Select
              label="Person"
              options={[{ value: "", label: "Everyone" }, ...users.map((u) => ({ value: u.id, label: displayName(u) }))]}
              value={actorId}
              onChange={(e) => filter(setActorId)(e.target.value)}
            />
            <Select
              label="Outcome"
              options={[
                { value: "", label: "All outcomes" },
                ...Object.entries(OUTCOMES).map(([value, label]) => ({ value, label })),
              ]}
              value={outcome}
              onChange={(e) => filter(setOutcome)(e.target.value)}
            />
            <Input label="From" type="date" value={from} onChange={(e) => filter(setFrom)(e.target.value)} />
            <Input label="To" type="date" value={to} onChange={(e) => filter(setTo)(e.target.value)} />
          </div>

          {eventsRes.status === "loading" ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : eventsRes.status === "error" ? (
            <ErrorBanner message={eventsRes.error.message} />
          ) : eventsRes.data.total === 0 ? (
            <div className="rounded-lg border border-line bg-white py-12 text-center">
              <p className="text-sm text-fg-muted">No security events.</p>
            </div>
          ) : (
            <>
              <Table>
                <Thead>
                  <Tr>
                    <Th>When</Th>
                    <Th>Type</Th>
                    <Th>Who</Th>
                    <Th>Object</Th>
                    <Th>Hub</Th>
                    <Th>Outcome</Th>
                    <Th>Address</Th>
                    <Th>Details</Th>
                  </Tr>
                </Thead>
                <Tbody>
                  {eventsRes.data.events.map((event, i) => (
                    <EventRow key={`${event.occurred_at}-${i}`} event={event} />
                  ))}
                </Tbody>
              </Table>
              <div className="mt-4 flex items-center justify-between">
                <p className="text-sm text-fg-muted">
                  {`Page ${eventsRes.data.page} of ${eventsRes.data.pages}, ${howMany(eventsRes.data.total, "event")}`}
                </p>
                <div className="flex gap-2">
                  <Button variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                    Previous
                  </Button>
                  <Button variant="secondary" disabled={page >= eventsRes.data.pages} onClick={() => setPage(page + 1)}>
                    Next
                  </Button>
                </div>
              </div>
            </>
          )}
        </div>
      </main>
    </>
  );
}

function EventRow({ event }: { event: SecurityEventPublic }) {
  const details = Object.entries(event.details).map(([name, value]) => `${name.replaceAll("_", " ")}: ${value}`);
  return (
    <Tr>
      <Td className="text-sm text-fg-muted">
        <time dateTime={event.occurred_at}>{parseApiDate(event.occurred_at).toLocaleString()}</time>
      </Td>
      <Td className="text-sm text-fg">{TYPES[event.type] ?? event.type}</Td>
      <Td className="text-sm text-fg-muted">
        {event.actor ? <span title={event.actor.email}>{event.actor.name}</span> : (event.actor_email ?? "—")}
      </Td>
      <Td className="text-sm text-fg-muted">
        {event.object_type ? `${OBJECTS[event.object_type]} ${event.object_id ?? ""}`.trim() : "—"}
      </Td>
      <Td className="text-sm text-fg-muted">{event.hub?.name ?? "—"}</Td>
      <Td className="text-sm text-fg-muted">{OUTCOMES[event.outcome]}</Td>
      <Td className="text-sm text-fg-muted">{event.source_address ?? "—"}</Td>
      <Td className="text-sm text-fg-muted">{details.length ? details.join(", ") : "—"}</Td>
    </Tr>
  );
}
