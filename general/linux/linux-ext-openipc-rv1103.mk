################################################################################
# OpenIPC RV1103: merge cmdline fragment after the last olddefconfig (pre-build)
#
# LINUX_KCONFIG_FIXUP_CMDS runs, then kconfig-package-regen-dot-config runs
# olddefconfig. That pass can drop CONFIG_CMDLINE_FORCE / CONFIG_CMDLINE, so
# merging in FIXUP_CMDS is too early — the final olddefconfig undoes it.
# LINUX_PRE_BUILD_HOOKS run after .stamp_kconfig_fixup_done, immediately before
# "make -C $(LINUX_DIR) all", so the merged .config is what gets compiled.
################################################################################

OPENIPC_RV1103_CMDLINE_FRAG = $(BR2_EXTERNAL)/../br-ext-chip-rockchip/board/rv1106/rv1103-luckfox-pico-plus-cmdline.fragment

define OPENIPC_RV1103_LINUX_CMDLINE_PRE_BUILD
	$(if $(filter rv1103,$(call qstrip,$(BR2_OPENIPC_SOC_MODEL))),@$(call MESSAGE,"OpenIPC RV1103: merge cmdline kconfig fragment (pre-build)"); \
		if [ -f "$(OPENIPC_RV1103_CMDLINE_FRAG)" ] && [ -f "$(LINUX_DIR)/.config" ]; then \
			MERGE="$(LINUX_DIR)/scripts/kconfig/merge_config.sh"; \
			[ -f "$$MERGE" ] || MERGE="$(LINUX_DIR)/support/kconfig/merge_config.sh"; \
			"$$MERGE" -m -O "$(LINUX_DIR)" "$(LINUX_DIR)/.config" \
				"$(OPENIPC_RV1103_CMDLINE_FRAG)"; \
		fi)
endef

LINUX_PRE_BUILD_HOOKS += OPENIPC_RV1103_LINUX_CMDLINE_PRE_BUILD
