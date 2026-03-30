#!/bin/bash
DATE=$(date +%y.%m.%d)
FILE=${TARGET_DIR}/usr/lib/os-release

echo OPENIPC_VERSION=${DATE:0:1}.${DATE:1} >> ${FILE}
date +GITHUB_VERSION="\"${GIT_BRANCH-local}+${GIT_HASH-build}, %Y-%m-%d"\" >> ${FILE}
echo BUILD_OPTION=${OPENIPC_VARIANT} >> ${FILE}
date +TIME_STAMP=%s >> ${FILE}

CONF="USES_GLIBC=y|OSDRV_T30=y|OSDRV_V85X=y|LIBV4L=y|MAVLINK_ROUTER=y|RUBYFPV=y|ONYXFPV=y|WIFIBROADCAST=y|WIFIBROADCAST_NG=y|AUDIO_PROCESSING_OPENIPC=y"
if ! grep -qP ${CONF} ${BR2_CONFIG}; then
	rm -f ${TARGET_DIR}/usr/lib/libstdc++*
fi

if grep -q "USES_MUSL=y" ${BR2_CONFIG}; then
	ln -sf libc.so ${TARGET_DIR}/lib/ld-uClibc.so.0
	ln -sf ../../lib/libc.so ${TARGET_DIR}/usr/bin/ldd
fi

LIST="${BR2_EXTERNAL_GENERAL_PATH}/scripts/excludes/${OPENIPC_SOC_MODEL}_${OPENIPC_VARIANT}.list"
if [ -f ${LIST} ]; then
	xargs -a ${LIST} -I % rm -f ${TARGET_DIR}%
fi

# Rockchip RV1103 (e.g. Luckfox Pico Plus): merge br-ext-chip-rockchip/overlay
# (Use script path + BR2_CONFIG / OPENIPC_SOC_MODEL — BR2_EXTERNAL_GENERAL_PATH
# is not always set in this hook.)
_ROOTFS_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
_GENERAL_DIR="$(dirname "${_ROOTFS_SCRIPT_DIR}")"
_OPENIPC_TOP="$(dirname "${_GENERAL_DIR}")"
_ROCK_OVERLAY="${_OPENIPC_TOP}/br-ext-chip-rockchip/overlay"

_is_rv1103=false
[ "${OPENIPC_SOC_MODEL}" = "rv1103" ] && _is_rv1103=true
if [ "${_is_rv1103}" != "true" ] && [ -n "${BR2_CONFIG}" ] && [ -f "${BR2_CONFIG}" ]; then
	grep -q 'BR2_OPENIPC_SOC_MODEL=.*rv1103' "${BR2_CONFIG}" && _is_rv1103=true
fi

if [ "${_is_rv1103}" = "true" ] && [ -d "${_ROCK_OVERLAY}" ]; then
	cp -a "${_ROCK_OVERLAY}/." "${TARGET_DIR}/"
	# Init scripts must be executable; overlay copies can preserve non-exec perms from the tree.
	for _init in \
		"${TARGET_DIR}/etc/init.d/S39luckfox-usb" \
		"${TARGET_DIR}/etc/init.d/S40network" \
		"${TARGET_DIR}/etc/init.d/S41luckfox-network"; do
		[ -f "${_init}" ] && chmod 755 "${_init}"
	done
fi
unset _ROOTFS_SCRIPT_DIR _GENERAL_DIR _OPENIPC_TOP _ROCK_OVERLAY _is_rv1103 _init 2>/dev/null || true
