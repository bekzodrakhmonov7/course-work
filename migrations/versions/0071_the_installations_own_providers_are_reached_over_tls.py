"""the installation's own providers are reached over TLS: their registered addresses become the TLS ones

The local model runtime and the two TEI services of an installation (compose.production.yaml) answered the other
containers in plain HTTP, at http://ollama:11434, http://reranking:80 and http://checking:80. They now answer only
over TLS, behind a front of their own, at https://ollama, https://reranking and https://checking (docs/adr/0030). A
registry that names one of the plain addresses, imported from providers.toml or saved on the administration page
before, is moved to the TLS one, so that an upgraded installation goes on answering; the address of a TEI provider
cannot be changed on the page at all. Any other address is left as it is: a provider on another server, or one
reached at 127.0.0.1 as in development.

Undone, the TLS addresses become the plain ones again.

Its revision is named apart from the numbered ones: where another revision revises 0070 too, a revision revising
both joins the two heads, as 0070 does.

Revision ID: 0071_internal_tls
Revises: 0070
Create Date: 2026-12-18
"""

import sqlalchemy as sa
from alembic import op


revision = '0071_internal_tls'
down_revision = '0070'
branch_labels = None
depends_on = None

# The address each of the installation's own providers was registered with, and the one it answers at now.
ADDRESSES = {
    'http://ollama:11434': 'https://ollama',
    'http://reranking:80': 'https://reranking',
    'http://reranking': 'https://reranking',
    'http://checking:80': 'https://checking',
    'http://checking': 'https://checking',
}

MOVE = sa.text("UPDATE providers SET address = :to WHERE rtrim(address, '/') = :was")


def upgrade() -> None:
    for plain, over_tls in ADDRESSES.items():
        op.execute(MOVE.bindparams(was=plain, to=over_tls))


def downgrade() -> None:
    for plain, over_tls in ADDRESSES.items():
        # The address with its port, where two plain ones were moved to one.
        if plain.count(':') == 2:
            op.execute(MOVE.bindparams(was=over_tls, to=plain))
