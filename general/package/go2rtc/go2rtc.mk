################################################################################
#
# go2rtc — pre-built binary from GitHub releases (avoids Go vendor step)
#
################################################################################

GO2RTC_VERSION = v1.9.14
GO2RTC_LICENSE = MIT
GO2RTC_LICENSE_FILES = LICENSE

# Architecture mapping: Buildroot arch → go2rtc release binary suffix
GO2RTC_ARCH = $(if $(BR2_arm),arm,$(if $(BR2_aarch64),arm64,$(if $(BR2_x86_64),amd64,$(if $(BR2_i386),386,arm))))

GO2RTC_SOURCE = go2rtc_linux_$(GO2RTC_ARCH)
GO2RTC_SITE = https://github.com/AlexxIT/go2rtc/releases/download/$(GO2RTC_VERSION)
GO2RTC_SITE_METHOD = wget

# The downloaded file is a raw binary, not an archive — copy it to the build dir.
# Buildroot stores downloaded files in $(DL_DIR)/$(pkgname)/$(SOURCE).
define GO2RTC_EXTRACT_CMDS
	mkdir -p $(@D)
	cp $(GO2RTC_DL_DIR)/$(GO2RTC_SOURCE) $(@D)/go2rtc
	chmod +x $(@D)/go2rtc
endef

define GO2RTC_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/go2rtc $(TARGET_DIR)/usr/bin/go2rtc
	$(INSTALL) -m 755 -d $(TARGET_DIR)/etc/init.d
	$(INSTALL) -m 755 -t $(TARGET_DIR)/etc/init.d $(GO2RTC_PKGDIR)/files/S96go2rtc
	$(INSTALL) -m 755 -d $(TARGET_DIR)/etc
	$(INSTALL) -m 644 -t $(TARGET_DIR)/etc/ $(GO2RTC_PKGDIR)/files/go2rtc.yaml
endef

$(eval $(generic-package))
