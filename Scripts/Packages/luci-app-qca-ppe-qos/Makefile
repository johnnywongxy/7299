# Copyright 2026 Julius Bairaktaris <julius@bairaktaris.de>
# Licensed to the public under the Apache License 2.0.
#
# Taken from JuliusBairaktaris/luci, branch luci-app-ppe-qos,
# applications/luci-app-qca-ppe-qos. This project installs the recipe under
# package/custom, so luci.mk is included through TOPDIR; the version is set
# here because the recipe is not built from a git checkout of the luci feed.

include $(TOPDIR)/rules.mk

PKG_VERSION:=1.0
PKG_RELEASE:=1
PKG_PO_VERSION:=1.0
PKG_SRC_VERSION:=1.0

PKG_MAINTAINER:=Julius Bairaktaris <julius@bairaktaris.de>
PKG_LICENSE:=Apache-2.0

LUCI_TITLE:=LuCI support for the Qualcomm PPE hardware QoS classifiers
LUCI_DEPENDS:=+qca-ppe-qos
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
