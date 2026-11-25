"use client";

import { Fragment, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { useRequireAccess, WikiTopbar } from "@/components/shell";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Table, Tbody, Td, Th, Thead, Tr } from "@/components/ui/table";
import { useResource } from "@/components/ui/use-resource";
import type { HubUsage, UsageToday } from "@/lib/api";
import { canSeeAdminArea } from "@/lib/permissions";

/** The start of a local day, as the server reads a moment; the day after it for the end of a period. */
const startOf = (day: string, daysLater = 0) => {
  const start = new Date(`${day}T00:00`);
  start.setDate(start.getDate() + daysLater);
  return start.toISOString();
};

const NUMBER = "text-right text-sm tabular-nums text-fg-muted";

/**
 * Usage, for system administrators: for the period picked, each hub and each person, across hubs and within each,
 * with the questions asked and the tokens in and out. Numbers and names only, never a question or an answer.
 */
export default function UsagePage() {
  const { user } = useAuth();
  const allowed = useRequireAccess(canSeeAdminArea(user), "/dashboard");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const usageRes = useResource(
    (api) => api.usage.read({ from: from ? startOf(from) : undefined, to: to ? startOf(to, 1) : undefined }),
    [from, to],
    { fallback: "Failed to load the usage", enabled: allowed }
  );
  if (!allowed) return null;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[{ label: "Administration", href: "/admin/users" }, { label: "Usage" }]}
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-6xl">
          <div className="mb-6">
            <h1 className="text-xl font-semibold text-fg">Usage</h1>
            <p className="mt-1 text-sm text-fg-muted">
              How many questions were asked and how many tokens went in and out, per hub and per person. Questions of
              deleted chat sessions and removed members count.
            </p>
          </div>

          <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-6">
            <Input label="From" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
            <Input label="To" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
          </div>

          {usageRes.status === "loading" ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : usageRes.status === "error" ? (
            <ErrorBanner message={usageRes.error.message} />
          ) : (
            <div className="space-y-8">
              <Today today={usageRes.data.today} />

              <section>
                <h2 className="mb-3 text-lg font-semibold text-fg">Hubs</h2>
                <Table label="Usage per hub">
                  <Thead>
                    <Tr>
                      <Th>Hub</Th>
                      <Figures />
                    </Tr>
                  </Thead>
                  <Tbody>
                    {usageRes.data.hubs.map((hub) => (
                      <Tr key={hub.hub_id}>
                        <Td className="text-sm text-fg">{hub.name}</Td>
                        <FigureCells figures={hub} />
                      </Tr>
                    ))}
                  </Tbody>
                </Table>
              </section>

              <section>
                <h2 className="mb-3 text-lg font-semibold text-fg">People</h2>
                {usageRes.data.people.length === 0 ? (
                  <div className="rounded-lg border border-line bg-white py-12 text-center">
                    <p className="text-sm text-fg-muted">No questions were asked in this period.</p>
                  </div>
                ) : (
                  <Table label="Usage per person">
                    <Thead>
                      <Tr>
                        <Th>Person</Th>
                        <Th>Email</Th>
                        <Th>Hub</Th>
                        <Figures />
                      </Tr>
                    </Thead>
                    <Tbody>
                      {usageRes.data.people.map((person) => (
                        <Fragment key={person.user_id}>
                          <Tr>
                            <Td className="text-sm font-medium text-fg">{person.name}</Td>
                            <Td className="text-sm text-fg-muted">{person.email}</Td>
                            <Td className="text-sm text-fg-muted">All hubs</Td>
                            <FigureCells figures={person} />
                          </Tr>
                          {person.per_hub.map((hub) => (
                            <Tr key={hub.hub_id}>
                              <Td />
                              <Td />
                              <Td className="pl-6 text-sm text-fg-muted">{hub.name}</Td>
                              <FigureCells figures={hub} />
                            </Tr>
                          ))}
                        </Fragment>
                      ))}
                    </Tbody>
                  </Table>
                )}
              </section>
            </div>
          )}
        </div>
      </main>
    </>
  );
}

function Figures() {
  return (
    <>
      <Th className="text-right">Questions</Th>
      <Th className="text-right">Tokens in</Th>
      <Th className="text-right">Tokens out</Th>
    </>
  );
}

function FigureCells({ figures }: { figures: Pick<HubUsage, "questions" | "tokens_in" | "tokens_out"> }) {
  return (
    <>
      <Td className={NUMBER}>{figures.questions.toLocaleString()}</Td>
      <Td className={NUMBER}>{figures.tokens_in.toLocaleString()}</Td>
      <Td className={NUMBER}>{figures.tokens_out.toLocaleString()}</Td>
    </>
  );
}

/** How much of a daily limit is used, as a whole percentage. */
const share = (tokens: number, limit: number) => `${Math.floor((tokens / limit) * 100)}%`;

/**
 * Today's use (UTC) against each hub's daily budget and each person's daily quota, so a system administrator sees who
 * is near a limit. A question past either is refused until the limits open again at the next UTC midnight.
 */
function Today({ today }: { today: UsageToday }) {
  const resets = new Date(today.resets_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  return (
    <section>
      <h2 className="text-lg font-semibold text-fg">Today</h2>
      <p className="mb-3 mt-1 text-sm text-fg-muted">
        Tokens in and out used today (UTC) against each hub&apos;s daily budget and each person&apos;s daily quota.
        They open again at {resets}.
      </p>
      <div className="space-y-4">
        <Table label="Today per hub">
          <Thead>
            <Tr>
              <Th>Hub</Th>
              <Th className="text-right">Tokens today</Th>
              <Th className="text-right">Daily budget</Th>
              <Th className="text-right">Used</Th>
            </Tr>
          </Thead>
          <Tbody>
            {today.hubs.map((hub) => (
              <Tr key={hub.id}>
                <Td className="text-sm text-fg">{hub.name}</Td>
                <Td className={NUMBER}>{hub.tokens.toLocaleString()}</Td>
                <Td className={NUMBER}>{today.hub_daily_tokens.toLocaleString()}</Td>
                <Td className={NUMBER}>{share(hub.tokens, today.hub_daily_tokens)}</Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
        {today.people.length === 0 ? (
          <div className="rounded-lg border border-line bg-white py-8 text-center">
            <p className="text-sm text-fg-muted">No one asked today.</p>
          </div>
        ) : (
          <Table label="Today per person">
            <Thead>
              <Tr>
                <Th>Person</Th>
                <Th>Email</Th>
                <Th className="text-right">Tokens today</Th>
                <Th className="text-right">Daily quota</Th>
                <Th className="text-right">Used</Th>
              </Tr>
            </Thead>
            <Tbody>
              {today.people.map((person) => (
                <Tr key={person.id}>
                  <Td className="text-sm font-medium text-fg">{person.name}</Td>
                  <Td className="text-sm text-fg-muted">{person.email}</Td>
                  <Td className={NUMBER}>{person.tokens.toLocaleString()}</Td>
                  <Td className={NUMBER}>{today.user_daily_tokens.toLocaleString()}</Td>
                  <Td className={NUMBER}>{share(person.tokens, today.user_daily_tokens)}</Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )}
      </div>
    </section>
  );
}
