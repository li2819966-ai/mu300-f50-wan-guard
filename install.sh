#!/bin/sh
# 蜂窝会话质量守护（wan-guard）一键安装脚本
# 适用：中兴 F50 / MU300 等基于 OpenClash(mihomo) 的 OpenWrt 系统
# 用法：sh install.sh [--install-deps]
# 打包测试可用：DESTDIR=/tmp/stage-root sh install.sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC_DIR="$SCRIPT_DIR/files"
DESTDIR="${DESTDIR:-}"
IS_STAGE=0
[ -n "$DESTDIR" ] && IS_STAGE=1
INSTALL_DEPS=0
for arg in "$@"; do
	case "$arg" in
		--install-deps) INSTALL_DEPS=1 ;;
		-h|--help) echo "用法: sh install.sh [--install-deps]  (支持 DESTDIR 沙箱安装)"; exit 0 ;;
		*) echo "未知参数: $arg" >&2; exit 2 ;;
	esac
done

[ -d "$SRC_DIR" ] || { echo "找不到安装目录 $SRC_DIR（请完整解压后再运行）" >&2; exit 1; }
if [ "$(id -u)" != "0" ]; then
	echo "请以 root 身份运行 install.sh" >&2
	exit 1
fi

check_deps() {
	ok=1
	for cmd in python3 curl uci ubus ping; do
		if ! command -v "$cmd" >/dev/null 2>&1; then
			echo "缺少命令: $cmd" >&2
			ok=0
		fi
	done
	if [ ! -d /usr/share/openclash ] && [ ! -x /etc/init.d/openclash ]; then
		echo "未检测到 OpenClash（本插件通过 mihomo API 做节点抽检与重拨后质检）" >&2
		ok=0
	fi
	[ "$ok" -eq 1 ]
}

if ! check_deps; then
	if [ "$INSTALL_DEPS" -eq 1 ] && [ "$IS_STAGE" -eq 0 ]; then
		if command -v apk >/dev/null 2>&1; then
			apk update && apk add python3 curl
		elif command -v opkg >/dev/null 2>&1; then
			opkg update && opkg install python3 curl
		fi
		check_deps || { echo "依赖仍不完整，请手动安装后重试。" >&2; exit 1; }
	else
		echo "依赖检查未通过。OpenWrt(apk) 可执行：apk add python3 curl，或加 --install-deps。" >&2
		exit 1
	fi
fi

BK_DIR="$DESTDIR/root/mu300-f50-wan-guard-backup/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BK_DIR"

(
	cd "$SRC_DIR"
	find . -type f | while IFS= read -r f; do
		rel="${f#./}"
		dest="$DESTDIR/$rel"
		if [ -f "$dest" ]; then
			mkdir -p "$BK_DIR/$(dirname "$rel")"
			cp -p "$dest" "$BK_DIR/$rel"
		fi
	done
)

(
	cd "$SRC_DIR"
	find . -type f | while IFS= read -r f; do
		rel="${f#./}"
		dest="$DESTDIR/$rel"
		mkdir -p "$(dirname "$dest")"
		cp "$SRC_DIR/$rel" "$dest.tmp"
		case "$rel" in
			etc/init.d/*|usr/sbin/*|usr/libexec/*|www/cgi-bin/*) chmod 0755 "$dest.tmp" ;;
			*) chmod 0644 "$dest.tmp" ;;
		esac
		mv -f "$dest.tmp" "$dest"
	done
)
chmod 700 "$BK_DIR" 2>/dev/null || true

# 默认参数文件：只在不存在时创建，升级绝不覆盖用户调好的值
if [ ! -f "$DESTDIR/etc/wan-guard-settings.json" ]; then
	cat > "$DESTDIR/etc/wan-guard-settings.json" <<'EOF'
{
  "wan_iface": "wan",
  "check_interval": 300,
  "confirm_delay": 45,
  "warmup_seconds": 90,
  "max_per_incident": 3,
  "max_per_day": 6,
  "pass_ratio": 0.625
}
EOF
	chmod 0644 "$DESTDIR/etc/wan-guard-settings.json"
fi

# 通知渠道配置：保存自有密钥的文件权限收紧到 0600，首次安装不写入任何密钥
if [ ! -f "$DESTDIR/etc/wan-guard-channel.json" ]; then
	printf '%s\n' '{"channel":"pushplus","use_bridge":true}' > "$DESTDIR/etc/wan-guard-channel.json"
fi
chmod 0600 "$DESTDIR/etc/wan-guard-channel.json"

if [ ! -f "$DESTDIR/etc/wan-guard-notify.json" ]; then
	printf '%s\n' '{"provider_alert":true,"provider_usage":true,"service_alert":true,"redial":true}' > "$DESTDIR/etc/wan-guard-notify.json"
	chmod 0644 "$DESTDIR/etc/wan-guard-notify.json"
fi

# 页面读取的 /www/*.json 软链指向 /tmp 状态文件
for n in wan-guard wan-guard-egress wan-guard-providers wan-guard-services wan-guard-notify-history; do
	ln -sfn "/tmp/$n.json" "$DESTDIR/www/$n.json"
done

for d in "$DESTDIR/usr/libexec/__pycache__" "$DESTDIR/www/cgi-bin/__pycache__" "$DESTDIR/usr/sbin/__pycache__"; do
	[ -d "$d" ] || continue
	find "$d" -maxdepth 1 -type f \( -name 'wan-guard*.pyc' -o -name 'wg_push*.pyc' \) -exec rm -f {} + 2>/dev/null || true
done

if [ "$IS_STAGE" -eq 0 ]; then
	rm -f /tmp/luci-indexcache* 2>/dev/null || true
	/etc/init.d/uhttpd reload >/dev/null 2>&1 || true
	/etc/init.d/wan-guard enable >/dev/null 2>&1 || true
	/etc/init.d/wan-guard restart >/dev/null 2>&1 || true
fi

echo ""
echo "=============================================================="
echo " 蜂窝会话质量守护 安装完成"
echo "=============================================================="
echo "覆盖前的旧文件已备份至: /root/mu300-f50-wan-guard-backup/"
echo "自有密钥配置文件: /etc/wan-guard-channel.json (0600)"
echo "参数调优配置文件: /etc/wan-guard-settings.json"
echo ""
echo "使用前请确认 OpenClash 生效 YAML 具备："
echo "  1) 隐藏选择组 _节点探测（use 指向各机场 provider，或用安装目录 tools/ensure-probe-config.py 自动补齐）"
echo "  2) 隐藏选择组 _出口探测 与 listeners 17891 / 17892（用于出口 IP 观测；缺组不影响核心重拨质检，但出口 IP 卡片会显示查询中）"
echo "  3) 本机蜂窝网络接口名为 wan（中兴 F50/MU300 OpenWrt 默认 proto=mu300cell；如不同请改 settings.json 的 wan_iface）"
echo ""
echo "浏览器登录 LuCI -> VPN -> 蜂窝会话质量守护 -> 「通知」页："
echo "  可直接填写自有 PushPlus Token 或钉钉 Webhook/加签 Secret，选择微信/钉钉/双通道并发送测试消息。"
echo "  也可勾选/取消「复用本机短信转发或微信推送配置」的桥接选项。"
echo ""
echo "卸载：sh uninstall.sh（加 --purge 同时删除自有密钥与参数配置文件）"
