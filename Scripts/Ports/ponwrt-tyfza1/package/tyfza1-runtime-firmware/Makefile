# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=tyfza1-runtime-firmware
PKG_VERSION:=1
PKG_RELEASE:=1
PKG_SOURCE_URL:=https://github.com/LeoooChen/PonWRT-TYFZA1/releases/download/v0.1.0-alpha
PKG_SOURCE:=tyfza1-runtime-inputs-v1.tar.gz
PKG_HASH:=2bdefa0f9b286815da3578301a6ef5892468b9667ac38193a3a77824ce41bfe9

include $(INCLUDE_DIR)/package.mk

define Package/tyfza1-runtime-firmware
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=TYFZA1 PON SerDes and Wi-Fi firmware
  URL:=https://github.com/LeoooChen/PonWRT-TYFZA1
  DEPENDS:=@TARGET_rtl9617c
  PKG_FLAGS:=nonshared
endef

define Package/tyfza1-runtime-firmware/description
  Common Realtek firmware for the Tianyi TYFZA1 that PonWRT-TYFZA1 extracts
  from the stock image: PON SerDes microcode and the RTL8852C / RTL8192XB
  Wi-Fi firmware and RF tables. Per-unit calibration data is not included;
  it is read from the device.
endef

define Build/Prepare
	rm -rf $(PKG_BUILD_DIR)
	mkdir -p $(PKG_BUILD_DIR)
	$(TAR) -C $(PKG_BUILD_DIR) -xzf $(DL_DIR)/$(PKG_SOURCE)
endef

define Build/Compile
endef

# The vendor files keep their own licence and are not committed here: the
# bundle is fetched and hash-checked at download time, like other firmware.
# It lists lib/ and two documentation files at its root, with no wrapper
# directory, so the default unpack would extract it next to the build
# directory instead of into it.
define Package/tyfza1-runtime-firmware/install
	$(INSTALL_DIR) $(1)/lib/firmware/realtek
	$(CP) $(PKG_BUILD_DIR)/lib/firmware/realtek/. $(1)/lib/firmware/realtek/
endef

$(eval $(call BuildPackage,tyfza1-runtime-firmware))
