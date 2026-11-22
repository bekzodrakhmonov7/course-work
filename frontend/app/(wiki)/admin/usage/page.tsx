"use client";

import { Fragment, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { useRequireAccess, WikiTopbar } from "@/components/shell";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Table, Tbody, Td, Th, Thead, Tr } from "@/components/ui/table";
import { useResource } from "@/components/ui/use-resource";
import type { HubUsage } from "@/lib/api";
import { canSeeAdminArea } from "@/lib/permissions";

/** The start of a local day, as the server reads a moment; the day after it for the end of a period. */
const startOf = (day: string, daysLater = 0) => {
  const start = new Date(`${day}T00:00`);
  start.setDate(start.getDate() + daysLater);
  return start.toISOString();
};

const NUMBER = "text-right text-[13px] tabular-nums text-[#434655]";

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
        breadcrumbs={[{ label: "Home", href: "/dashboard" }, { label: "Admin", href: "/admin/users" }, { label: "Usage" }]}
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-6xl">
          <div className="mb-6">
            <h1 className="text-2xl font-semibold text-[#0B1C30]">Usage</h1>
            <p className="mt-1 text-[13px] text-[#737686]">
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
              <section>
                <h2 className="mb-3 text-lg font-semibold text-[#0B1C30]">Hubs</h2>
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
                        <Td className="text-[13px] text-[#0B1C30]">{hub.name}</Td>
                        <FigureCells figures={hub} />
                      </Tr>
                    ))}
                  </Tbody>
                </Table>
              </section>

              <section>
                <h2 className="mb-3 text-lg font-semibold text-[#0B1C30]">People</h2>
                {usageRes.data.people.length === 0 ? (
                  <div className="rounded-lg border border-[#C3C6D7] bg-white py-12 text-center">
                    <p className="text-sm text-[#737686]">No questions were asked in this period.</p>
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
                            <Td className="text-[13px] font-medium text-[#0B1C30]">{person.name}</Td>
                            <Td className="text-[13px] text-[#434655]">{person.email}</Td>
                            <Td className="text-[13px] text-[#434655]">All hubs</Td>
                            <FigureCells figures={person} />
                          </Tr>
                          {person.per_hub.map((hub) => (
                            <Tr key={hub.hub_id}>
                              <Td />
                              <Td />
                              <Td className="pl-6 text-[13px] text-[#434655]">{hub.name}</Td>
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
