#!/bin/sh
# Writes the database's certificate and its private key (ADR-0029), as `make secrets` runs it on the host: a
# self-signed certificate for the name the database answers on inside the project, valid for ten years. Every
# container that connects to the database is given the certificate and trusts it alone, checking the name; the
# database is given both and takes no connection without TLS (pg_hba.conf). A pair that exists is kept. The key is
# never printed. To replace the pair: delete both files, `make secrets`, `make down`, `make up`.

set -eu

secrets=${1:?usage: database-certificate.sh <secrets folder> [<name of the database>]}
name=${2:-postgres}
certificate="$secrets/postgres_certificate"
key="$secrets/postgres_key"

if [ -e "$certificate" ] && [ -e "$key" ]; then
	echo "kept     $certificate"
	echo "kept     $key"
	exit 0
fi
if [ -e "$certificate" ] || [ -e "$key" ]; then
	echo "make: Only one of $certificate and $key is there, and one is of no use without the other. Delete it, then: make secrets" >&2
	exit 1
fi
if ! command -v openssl >/dev/null; then
	echo "make: The openssl command is missing: it makes the database's certificate. Install OpenSSL, then: make secrets" >&2
	exit 1
fi

# The certificate is its own authority: the one certificate the clients trust is the one the database shows. The
# extensions are given here, so that the machine's own OpenSSL configuration adds none.
configuration=$(mktemp)
trap 'rm -f "$configuration" "$key.partial" "$certificate.partial"' EXIT
cat > "$configuration" <<CONFIGURATION
[req]
distinguished_name = subject
x509_extensions = extensions
prompt = no
[subject]
CN = $name
[extensions]
basicConstraints = critical, CA:TRUE, pathlen:0
keyUsage = critical, digitalSignature, keyCertSign
subjectAltName = DNS:$name
subjectKeyIdentifier = hash
CONFIGURATION
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -sha256 -days 3650 \
	-config "$configuration" -keyout "$key.partial" -out "$certificate.partial" 2>/dev/null \
	|| { echo "make: openssl could not make the database's certificate." >&2; exit 1; }
# Readable by all and writable by none, as every secret file is: the folder is the operator's alone.
chmod 444 "$key.partial" "$certificate.partial"
mv "$key.partial" "$key"
mv "$certificate.partial" "$certificate"
echo "written  $certificate"
echo "written  $key"
