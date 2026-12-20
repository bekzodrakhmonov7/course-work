#!/bin/sh
# Writes, into the folder of the secret files, the installation's internal authority and the certificate of each
# service the wiki's containers reach over HTTP (docs/adr/0030): the API, the web client, the local model runtime and
# the two TEI services.
#
#   sh internal-certificates.sh <folder of the secret files>
#
# The authority is the installation's own: `internal_ca.crt` is its certificate, which the containers that call a
# service are given to check the service by, and `internal_ca.key` its key, the operator's alone (0400) and handed to
# no container. Each service gets `internal_<service>.crt`, issued by the authority for the names the service is
# reached by, and `internal_<service>.key`. Nothing that exists is overwritten, so a second run changes nothing; a
# certificate is renewed by deleting its two files and running this again (README, "The internal certificates"). A
# certificate that ends within 90 days is said. It needs the `openssl` command.
set -eu

folder=${1:?"usage: internal-certificates.sh <folder of the secret files>"}
# The services, each with the names it is reached by; the first is the one its certificate is named after.
SERVICES="api web ollama reranking checking"
names_of() {
	case "$1" in
	# The reverse proxy's name for the API, the API's own, and the address its container checks itself at.
	api) echo "DNS:api-for-proxy,DNS:api,IP:127.0.0.1" ;;
	*) echo "DNS:$1" ;;
	esac
}
DAYS=3650
SOON=$((90 * 24 * 60 * 60))

refuse() {
	echo "internal-certificates: $1" >&2
	exit 1
}

command -v openssl >/dev/null 2>&1 \
	|| refuse "the openssl command is missing: install it (README, \"What the server needs\"), then run this again"

mkdir -p "$folder"
chmod 700 "$folder"
authority="$folder/internal_ca.crt"
authority_key="$folder/internal_ca.key"
working=$(mktemp -d)
trap 'rm -rf "$working"' EXIT

key() { openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out "$1" 2>/dev/null; }

if [ -e "$authority" ] && [ -e "$authority_key" ]; then
	echo "kept     $authority"
elif [ -e "$authority" ] || [ -e "$authority_key" ]; then
	refuse "of $authority and $authority_key only one exists. Put the other back; or, for a new authority, \
delete it and every $folder/internal_*.crt and $folder/internal_*.key, then run this again"
else
	for service in $SERVICES; do
		[ ! -e "$folder/internal_$service.crt" ] || refuse "$folder/internal_$service.crt exists and the authority \
that issued it does not. Delete it and its key, then run this again"
	done
	cat > "$working/authority.cnf" <<-'END'
		[req]
		distinguished_name = name
		x509_extensions = authority
		prompt = no
		[name]
		CN = Wiki internal authority
		[authority]
		basicConstraints = critical, CA:TRUE, pathlen:0
		keyUsage = critical, keyCertSign, cRLSign
		subjectKeyIdentifier = hash
	END
	(umask 077; key "$authority_key")
	openssl req -new -x509 -key "$authority_key" -config "$working/authority.cnf" -days "$DAYS" -out "$authority"
	chmod 400 "$authority_key"
	chmod 444 "$authority"
	echo "written  $authority"
fi

for service in $SERVICES; do
	certificate="$folder/internal_$service.crt"
	certificate_key="$folder/internal_$service.key"
	if [ -e "$certificate" ] && [ -e "$certificate_key" ]; then
		echo "kept     $certificate"
		continue
	fi
	[ ! -e "$certificate" ] && [ ! -e "$certificate_key" ] \
		|| refuse "of $certificate and $certificate_key only one exists. Delete it, then run this again"
	cat > "$working/service.cnf" <<-END
		basicConstraints = critical, CA:FALSE
		keyUsage = critical, digitalSignature
		extendedKeyUsage = serverAuth
		subjectAltName = $(names_of "$service")
		authorityKeyIdentifier = keyid
	END
	# Each file takes its own name only when whole: the key is readable by all inside the operator's folder, as every
	# secret file is, since the containers do not run as the operator.
	key "$working/key"
	openssl req -new -key "$working/key" -subj "/CN=$service" -out "$working/request"
	openssl x509 -req -in "$working/request" -CA "$authority" -CAkey "$authority_key" \
		-set_serial "0x$(openssl rand -hex 16)" -days "$DAYS" -extfile "$working/service.cnf" \
		-out "$working/certificate" 2>/dev/null \
		|| refuse "the certificate of $service could not be issued by $authority"
	chmod 444 "$working/key" "$working/certificate"
	mv "$working/key" "$certificate_key"
	mv "$working/certificate" "$certificate"
	echo "written  $certificate"
done

for service in $SERVICES; do
	openssl verify -CAfile "$authority" "$folder/internal_$service.crt" >/dev/null 2>&1 \
		|| refuse "$folder/internal_$service.crt was not issued by $authority. Delete it and its key, then run this again"
done
for certificate in "$authority" $(for service in $SERVICES; do echo "$folder/internal_$service.crt"; done); do
	openssl x509 -in "$certificate" -noout -checkend "$SOON" >/dev/null \
		|| echo "internal-certificates: $certificate ends within 90 days, on \
$(openssl x509 -in "$certificate" -noout -enddate | cut -d= -f2): renew it (README, \"The internal certificates\")" >&2
done
