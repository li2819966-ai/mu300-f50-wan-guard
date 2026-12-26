#!/bin/sh
# 蜂窝会话质量守护卸载脚本
# 默认保留 /etc/wan-guard-*.json（参数与自有密钥）及 OpenClash YAML；--purge 额外删除这三个配置
set -eu

DESTDIR="${DESTDIR:-}"
IS_STAGE=0
[ -n "$DESTDIR" ] && IS_STAGE=1
PURGE=0
for arg in "$@"; do
	case "$arg" in
		--purge) PURGE=1 ;;
		-h|--help) echo "用法: sh uninstall.sh [--purge]"; exit 0 ;;
		*) echo "未知参数: $arg" >&2; exit 2 ;;
	esac
done

if [ "$(id -u)" != "0" ]; then
	echo "请以 root 身份运行 uninstall.sh" >&2
	exit 1
fi

if [ "$IS_STAGE" -eq 0 ] && [ -x /etc/init.d/wan-guard ]; then
	/etc/init.d/wan-guard stop >/dev/null 2>&1 || true
	/etc/init.d/wan-guard disable >/dev/null 2>&1 || true
fi

rm -f "$DESTDIR/usr/sbin/wan-guard"
rm -f "$DESTDIR/usr/libexec/wg_push.py"
rm -f "$DESTDIR/www/cgi-bin/wan-guard"
rm -f "$DESTDIR/www/wan-guard.html"
rm -f "$DESTDIR/www/luci-static/resources/view/wan-guard/status.js"
rmdir "$DESTDIR/www/luci-static/resources/view/wan-guard" 2>/dev/null || true
rm -f "$DESTDIR/usr/share/luci/menu.d/luci-app-wan-guard.json"
rm -f "$DESTDIR/etc/init.d/wan-guard"

for d in "$DESTDIR/usr/libexec/__pycache__" "$DESTDIR/www/cgi-bin/__pycache__" "$DESTDIR/usr/sbin/__pycache__"; do
	[ -d "$d" ] || continue
	find "$d" -maxdepth 1 -type f \( -name 'wan-guard*.pyc' -o -name 'wg_push*.pyc' \) -exec rm -f {} + 2>/dev/null || true
done

for n in wan-guard wan-guard-egress wan-guard-providers wan-guard-services wan-guard-notify-history; do
	f="$DESTDIR/www/$n.json"
	if [ -L "$f" ] && [ "$(readlink "$f" 2>/dev/null || true)" = "/tmp/$n.json" ]; then
		rm -f "$f"
	fi
done
rm -f "$DESTDIR/tmp/wan-guard-cmd.json" 2>/dev/null || true

if [ "$PURGE" -eq 1 ]; then
	rm -f "$DESTDIR/etc/wan-guard-settings.json"
	rm -f "$DESTDIR/etc/wan-guard-channel.json"
	rm -f "$DESTDIR/etc/wan-guard-notify.json"
fi

if [ "$IS_STAGE" -eq 0 ]; then
	rm -f /tmp/luci-indexcache* 2>/dev/null || true
	/etc/init.d/uhttpd reload >/dev/null 2>&1 || true
fi

echo "蜂窝会话质量守护已卸载。未改动 OpenClash YAML，也未重启 OpenClash。"
[ "$PURGE" -eq 1 ] || echo "参数与通知密钥文件已保留在 /etc/wan-guard-*.json；如需删除请执行 sh uninstall.sh --purge。"
