#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Provide the FIT signing key the TYFZA1 bootloader verifies against.
# Usage: prepare-signing-keys.sh key-directory
#
# PonWRT-TYFZA1 signs with a key of its own when one is configured and
# otherwise downloads Realtek's publicly available verification key. The key
# is not committed here either; it is fetched once per download cache and
# checked against the hash published by the port.
set -eu
export PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin
keydir=${1:?Usage: prepare-signing-keys.sh key-directory}
url=https://raw.githubusercontent.com/jameywine/GPL-for-GP3000/5090fbcb6ba743dd7b1314811ef557bad0460147/bootloader/Verified_Boot/verifed_key_06-04-2020/dev.key
sha256=bea80932793531fe263f62bf4de3ee95754ea7b9766eda23a418c22f06ce127f

umask 077
mkdir -p "$keydir"
if [ ! -s "$keydir/dev.key" ]; then
    curl --fail --location --retry 3 --connect-timeout 15 --max-time 60 \
        "$url" --output "$keydir/dev.key.tmp"
    echo "$sha256  $keydir/dev.key.tmp" | sha256sum -c -
    mv "$keydir/dev.key.tmp" "$keydir/dev.key"
fi
if [ ! -s "$keydir/dev.crt" ]; then
    openssl req -new -x509 -key "$keydir/dev.key" -out "$keydir/dev.crt.tmp" \
        -subj /CN=TYFZA1-FIT -days 3650
    mv "$keydir/dev.crt.tmp" "$keydir/dev.crt"
fi
