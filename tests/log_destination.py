"""A log destination for the tests (docs/adr/0032): a syslog server over TLS on the local address, which asks every
client for a certificate of its authority, and the authorities and certificates made for it.

`Authority` signs certificates; `folder_of` writes the three files the wiki is given (ca.crt, client.crt, client.key);
`FakeLogDestination` listens and keeps each message it was sent, read by octet counting (RFC 5425).
"""

import asyncio
import ssl
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


def _name(common_name: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def _pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )


class Authority:
    """A certificate authority of a test, and the certificates it signs."""

    def __init__(self, name: str = "the organisation's log authority") -> None:
        self._key = ec.generate_private_key(ec.SECP256R1())
        self._certificate = self._signed(_name(name), self._key.public_key(), authority=True)

    def _signed(self, subject: x509.Name, public_key, *, authority: bool = False, extensions=()) -> x509.Certificate:
        now = datetime.now(UTC)
        builder = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(subject if authority else self._certificate.subject)
            .public_key(public_key)
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=authority, path_length=None), critical=True)
            # Python checks certificates strictly: both key identifiers, and an authority that may sign.
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(self._key.public_key()), critical=False)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True, key_cert_sign=authority, crl_sign=authority, content_commitment=False,
                    key_encipherment=False, data_encipherment=False, key_agreement=False, encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
        )
        for extension in extensions:
            builder = builder.add_extension(extension, critical=False)
        return builder.sign(self._key, hashes.SHA256())

    @property
    def certificate(self) -> bytes:
        return self._certificate.public_bytes(serialization.Encoding.PEM)

    def issue(self, common_name: str, *, host: str | None = None) -> tuple[bytes, bytes]:
        """A certificate and its key, in PEM: a server's for `host`, or a client's when no host is named."""
        key = ec.generate_private_key(ec.SECP256R1())
        usage = ExtendedKeyUsageOID.SERVER_AUTH if host else ExtendedKeyUsageOID.CLIENT_AUTH
        extensions = [x509.ExtendedKeyUsage([usage])]
        if host:
            extensions.append(x509.SubjectAlternativeName([x509.DNSName(host)]))
        certificate = self._signed(_name(common_name), key.public_key(), extensions=extensions)
        return certificate.public_bytes(serialization.Encoding.PEM), _pem(key)


def folder_of(folder: Path, trusted: Authority, proving: Authority | None = None) -> Path:
    """The folder of a log destination's files as the wiki is given it: the authority it trusts the destination by, and
    a client certificate and key issued by `proving` (the same authority unless named)."""
    folder.mkdir(parents=True, exist_ok=True)
    certificate, key = (proving or trusted).issue("wiki")
    (folder / "ca.crt").write_bytes(trusted.certificate)
    (folder / "client.crt").write_bytes(certificate)
    (folder / "client.key").write_bytes(key)
    return folder


class FakeLogDestination:
    """A log destination on the local address: `messages` holds each message it was sent, in order.

        async with FakeLogDestination(authority, tmp_path) as destination: ... destination.port

    Its certificate is `authority`'s, for `host`; it takes only a client that shows a certificate of `authority`.
    """

    def __init__(self, authority: Authority, folder: Path, *, host: str = "localhost", port: int = 0) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        certificate, key = authority.issue("the log destination", host=host)
        (folder / "server.crt").write_bytes(certificate)
        (folder / "server.key").write_bytes(key)
        (folder / "authority.crt").write_bytes(authority.certificate)
        self._context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self._context.load_cert_chain(folder / "server.crt", folder / "server.key")
        self._context.load_verify_locations(folder / "authority.crt")
        self._context.verify_mode = ssl.CERT_REQUIRED
        self.port = port
        self.messages: list[str] = []
        self.connections = 0
        self._server: asyncio.Server | None = None

    async def _take(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.connections += 1
        try:
            while True:
                size = int((await reader.readuntil(b" "))[:-1])
                self.messages.append((await reader.readexactly(size)).decode("utf-8"))
        except (asyncio.IncompleteReadError, ConnectionError, ssl.SSLError):
            pass
        finally:
            writer.close()

    async def __aenter__(self) -> "FakeLogDestination":
        self._server = await asyncio.start_server(self._take, "127.0.0.1", self.port, ssl=self._context)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *error) -> None:
        self._server.close()
        await self._server.wait_closed()
