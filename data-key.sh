#!/bin/sh
# Adds a data key (ADR-0026), as `make data-key` runs it on the host: appends to the data-keys file named a line with
# the next key number and 32 fresh random bytes in base64. No line already there is changed, so no key is lost. The
# key itself is never printed. The wiki writes with it once restarted; the README, "Rotating the data keys", says what
# follows.

set -eu

file=${1:?usage: data-key.sh <data-keys file>}
if [ ! -f "$file" ]; then
	echo "data-key: The data-keys file $file is missing. Run: make secrets (it writes the first data key)" >&2
	exit 1
fi

newest=$(awk 'NF { if ($1 + 0 > newest) newest = $1 + 0 } END { print newest + 0 }' "$file")
number=$((newest + 1))
key=$(head -c 32 /dev/urandom | base64 | tr -d '\n')
# `make secrets` left the file readable by all and writable by none (0444); so it is again once the key is added.
chmod u+w "$file"
trap 'chmod 444 "$file"' EXIT
# A last line without its newline would otherwise run into the new one.
if [ -s "$file" ] && [ "$(tail -c 1 "$file" | od -An -c | tr -d ' ')" != '\n' ]; then
	printf '\n' >> "$file"
fi
printf '%s %s\n' "$number" "$key" >> "$file"
echo "Added data key $number to $file. Restart the wiki (make up), then re-encrypt the stored data (README, \"Rotating the data keys\")."
