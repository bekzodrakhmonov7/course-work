---
status: accepted
date: 2026-11-09
---

# Hub state lives in the shell layout, keyed by the route param

The frontend shell (session gate and sidebar) is a route-group layout, `frontend/app/(wiki)/layout.tsx`, and the sidebar must show the active hub's pages and chat sessions. A React context provided in `hubs/[hubId]/layout.tsx` would be invisible to that sidebar, because the sidebar renders in the parent layout. We therefore keep `HubProvider`, `HubListProvider` and `ChatSessionsProvider` in the shell layout and derive the active hub from `useParams()` there (a parent layout sees its children's dynamic params). `hubs/[hubId]/layout.tsx` is only a gate that renders loading and error states until the hub is ready, so pages below it call `useActiveHub()` without null checks.

## Considered options

- **Provider in `hubs/[hubId]/layout.tsx`, sidebar fetches its own page list.** Re-creates the duplicate `GET /hubs/{id}/pages` and `GET /hubs` requests that motivated the change.
- **Parallel route slot (`@sidebar`) under the hub layout.** Correct, but heavy routing machinery for one sidebar.
- **Chosen: providers in the shell, keyed by `hubId` from the URL.** The provider must handle `hubId` changing in place (layouts persist across sibling dynamic routes): it resets to loading and drops responses from a superseded load.

## Consequences

- Hub state is "idle" on routes outside a hub; the sidebar and gate branch on `status`.
- Mutations that change the page list call `refreshPages()`; wrapping the mutating API calls in the provider is left to the page-content module.
- Derived permissions ("may edit", "may manage") are not computed here; the provider exposes the raw role for the permissions module to interpret.
- Who may open a screen is decided by a gate layout too, never by the screen: `admin/layout.tsx` lets in system administrators, and `hubs/[hubId]/(screens)/layout.tsx` lets into each hub screen the members its `canSee` in `HUB_SCREENS` (`lib/screens.ts`) names. That table and `ADMIN_SCREENS` name each screen once (title, icon, who has it) for the sidebar, the breadcrumb and the heading.
