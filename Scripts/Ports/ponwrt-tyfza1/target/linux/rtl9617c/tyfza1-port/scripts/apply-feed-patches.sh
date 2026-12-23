#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Apply PonWRT-TYFZA1's patches to the packages and luci feeds.
# The feeds are separate repositories, so the patches cannot be committed;
# scripts/feeds calls this after every update, before indexing. Idempotent.
set -eu
export PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin
PORT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
TREE=$(CDPATH= cd -- "$PORT/../../../.." && pwd)
[ -d "$TREE/feeds/packages/.git" ] && [ -d "$TREE/feeds/luci/.git" ] || exit 0
cd "$TREE"

# ttyd and iperf3 take source patches through their package directories.
if [ -d feeds/packages/utils/ttyd ]; then
    mkdir -p feeds/packages/utils/ttyd/patches
    cp "$PORT/port/host-patches/190-ttyd-foreign-uv-loop.patch" feeds/packages/utils/ttyd/patches/
fi
if [ -d feeds/packages/net/iperf3 ]; then
    mkdir -p feeds/packages/net/iperf3/patches
    cp "$PORT/port/host-patches/900-gro-blocking.patch" feeds/packages/net/iperf3/patches/900-gro-blocking.patch
fi
for change in 191-ttyd-package-defaults.patch 194-samba4-share-defaults.patch \
    195-openvswitch-crc32c.patch 196-batman-native-cfg80211.patch; do
    patch_file="$PORT/port/host-patches/$change"
    git -C feeds/packages apply --reverse --check "$patch_file" 2>/dev/null ||
        git -C feeds/packages apply "$patch_file"
done
sh "$PORT/port/scripts/apply-luci-patches.sh" "$TREE"
