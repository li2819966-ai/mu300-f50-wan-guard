> 免责声明（AI 编写说明）
>
> 本项目（包括姊妹项目 mu300-f50-sub-manager）均由 AI 编写完成，代码虽已在真机做过基础测试，但仅供参考，不保证适用于所有固件、内核与网络环境。插件涉及节点切换、配置重建、OpenClash/mihomo 重启与蜂窝 WAN 重拨等系统级操作，使用前请务必备份好自己的配置与订阅链接；因使用本项目产生的任何直接或间接损失，作者不承担任何责任，使用风险自负。

# 蜂窝会话质量守护（wan-guard）for MU300 / 中兴 F50

## 首次使用速览（5 分钟跑起来）

1. **准备环境**：中兴 F50 / MU300 OpenWrt（`network.wan` 为蜂窝拨号接口），已安装 OpenClash（mihomo 普通内核或 Smart 内核均可），带 `python3`、`curl`。
2. **下载并安装**（安装脚本不会修改 OpenClash YAML，也不会重启 OpenClash）：

   ```sh
   cd /tmp
   # 路由器能直连 GitHub 时一键下载；不能直连就电脑下载后用 scp 上传为 /tmp/wan-guard.tar.gz
   curl -L -o wan-guard.tar.gz https://github.com/li2819966-ai/mu300-f50-wan-guard/releases/download/v1.0.0/mu300-f50-wan-guard-1.0.0.tar.gz
   tar -xzf wan-guard.tar.gz && cd mu300-f50-wan-guard-1.0.0
   sh install.sh
   ```
3. **补齐探测辅助组**（原生 OpenClash 配置默认通常没有 `_节点探测` 组，单独装本项目时这一步建议先做）：
   - **方式 A（一键自动补齐，推荐）**：在解压目录运行 `python3 tools/ensure-probe-config.py --apply --restart`。工具会自动读取你 YAML 里现有的全部 `proxy-providers` 键名填入 `use`，**保留 `DIRECT` 兜底防空组**，写入前自动备份原 YAML 并通过 `mihomo -t` 校验后才替换、重启。
   - **方式 B（手工 YAML 模板）**：复制本仓库的 `examples/probe-helpers.template.yaml`，按里面的中文注释把 2 个组和 2 段 `listeners` 合并进你当前生效的 YAML（不要整份覆盖），然后在 OpenClash 页面重启服务。若你同时安装了项目一 `mu300-f50-sub-manager`，也可以把订阅管家的 UCI 参数 `openclash.ocsub.ensure_probe_groups` 设为 `1`，由订阅管家每次重建时自动维护这些组和端口。
4. **打开页面与接口确认**：先登录 LuCI（`http://<路由器IP>`），进入 **VPN → 蜂窝会话质量守护**。守护会自动从当前 YAML 读取 mihomo API 端口和 `secret`、自动跟随 `mixed-port` 本地代理端口，**不配置任何推送密钥也会开始自动质检与按强度恢复**。
5. **配置自己的通知渠道**：进入页面「通知」标签，在「通知渠道独立配置」里填入你自己的 PushPlus Token 或钉钉机器人 Webhook 与加签 Secret 保存（默认通道为 PushPlus，可切到钉钉或双通道；不想借用其他插件配置时取消勾选桥接选项）。如果你的日常组名不叫 `手动选择` 或蜂窝接口不叫 `wan`，在 `/etc/wan-guard-settings.json` 中改 `select_group` / `wan_iface` 即可热加载生效。


`mu300-f50-wan-guard` 是专为 **中兴 F50（型号 MU300）等蜂窝随身 Wi-Fi（CPE）的 OpenWrt 固件**设计、搭配 **OpenClash(mihomo)** 使用的会话质量守护插件。

它针对的是这一类非常典型、但普通断网重拨脚本识别不了的情况：

> **4G/5G 信号强度看着正常，蜂窝拨号接口 `network.wan` 也还是 `up`（IP 都没掉），但代理上网时好时坏、延迟飙升、大批机场节点超时，或者内核重启/集中测速后订阅里一片 `alive=false` 假死。**

这种时候直接重启整机太重，无差别断网重拨又可能越拨越乱。本插件通过**多机场抽样实测 + 国内直连对照 + 多轮确认 + 重拨配额与冷却**，只在确认是蜂窝会话劣化且值得重拨时才执行 `wan` 接口 down/up，并提供完整的 Web 可视化面板与微信/钉钉通知中心。

> 适用对象与边界
> - **主打系统**：中兴 F50 / MU300（UMS9620，`armsr/armv8`）定制 OpenWrt（实测环境为 OpenWrt 25.12 系，ucode 版 LuCI，`network.wan` 的 `proto` 为 `mu300cell`）。
> - **内核兼容性**：普通 mihomo（官方 Meta）内核和 Smart 内核都可以。守护只用标准 mihomo API（`/proxies`、`/providers/proxies`、节点测活）做抽样质检，不依赖 Smart 专属功能；只有你的 YAML 里使用 `type: smart`、`uselightgbm` 等字段时才需要 Smart 内核。
> - **核心依赖**：OpenClash（mihomo 普通内核或 Smart 内核，提供标准控制器 API `/proxies`、`/providers/proxies`）、Python 3、`curl`、`ping`、`ubus`、`uci`、LuCI(uhttpd)。核心守护本身**不需要 Ruby**；只有附带辅助工具 `tools/ensure-probe-config.py` 用 Ruby 读写 YAML（OpenClash 环境自带）。
> - **信号卡片**：默认通过 `ubus call mu300.modem signal '{"slot":"0"}'` 读取 RSRP/RSRQ/SINR/频段；若该接口不存在（非中兴 UMS9620 平台），信号卡片自动留空，不影响核心质检与重拨功能。
> - 本开源版**不包含** config-guard（配置漂移守护/守护离线看门狗）和 TG 群消息监听脚本，页面与通知开关中对应的卡片和开关也已移除。

---

## 界面预览

以下截图取自中兴 F50（MU300）LuCI 后台「**VPN → 蜂窝 · 机场质量守护**」，展示会话质量仪表与网络连通性区域。面板卡片本身为亮色设计，这里分别展示在猫点饭深色、浅色 LuCI 外壳下的效果；WAN 会话 IP、出口 IPv4/IPv6 与出口节点名称均已打码。

### 深色 LuCI 环境

![蜂窝会话质量守护深色 LuCI 环境预览](docs/images/wan-guard-preview-dark.png)

### 浅色 LuCI 环境

![蜂窝会话质量守护浅色 LuCI 环境预览](docs/images/wan-guard-preview-light.png)

---

## 1. 工作原理（为什么不会乱重拨）

### 1.1 蜂窝会话抽样质检与自动重拨

- **机场自动发现，不写死名单**：从 mihomo `/providers/proxies` 自动找出所有 `vehicleType` 为 `HTTP` / `Inline` / `File` 的订阅 provider（随你增删机场自动适配）。
- **隐藏探测组 `_节点探测` 抽样实测**：每轮从不同机场分层抽样（兼顾 TCP、UDP、IPv6 节点，不足 8 家时把样本均摊到各家；超过 12 家时每轮随机抽 12 家），把 `_节点探测` 依次切到样本节点，通过该节点请求 `https://www.gstatic.com/generate_204`（默认 4 秒超时）。
  - 因为只切换隐藏组 `_节点探测`，**不会改动你日常使用的「手动选择 / 节点选择 / 自动选择」组**。
- **通过线**：默认样本成功率 ≥ `62.5%` 判定本轮合格（阈值 `pass_ratio` 可调）。若出现平均延迟过高、高延迟样本占比过高，也会按慢会话规则判差。
- **连续多轮确认才动手**：首轮不合格后不会立刻重拨，而是等 `confirm_delay`（默认 45 秒）复检确认；避免蜂窝网络一次瞬时抖动触发重拨。
- **国内直连对照保护**：
  - 触发自动重拨前会测试 `DIRECT` 出口直连国内目标（默认 `https://www.baidu.com`）。
  - 如果**国内直连也不通**，说明是蜂窝链路整体掉线/欠费/APN 故障或基站问题，而不是代理会话质量问题——此时**跳过代理重拨**，只记录事件（整体断网兜底可交给固件自带的 watchcat 类断网守护）。
- **重拨动作**：`ubus call network.interface.<wan_iface> down` → `up`（默认接口 `wan`，即 F50/MU300 上的 `mu300cell` 蜂窝接口）。等待重新获取 IPv4 地址后进入静置期 `warmup_seconds`（默认 90 秒），然后再复检会话。
- **配额与冷却（防止反复重拨死循环）**：
  - 单次故障最多重拨 `max_per_incident` 次（默认 3 次）；达到上限仍未合格，暂停自动重拨冷却 30 分钟再试。
  - 每日最多重拨 `max_per_day` 次（默认 6 次）；达到当日上限后暂停自动重拨到次日（仍可监测）。
  - 页面可随时**手动重拨、立即质检、暂停自动重拨 1 小时 / 恢复自动重拨**。

### 1.2 机场订阅存活监控、抽检与「串行定向洗白」

很多用户遇到过：重启 OpenClash 或内核切换后，明明节点都能用，订阅存活率却长期显示 10%~40%，引发误报。

- **后台 60 秒快照巡检**：读取各 provider 的 `alive` 比例与订阅套餐流量/到期信息。
  - 存活率低时不会立刻怪罪蜂窝网络：先用 mihomo 对该机场**少量随机节点实测复核**（默认每家 4 个、需连续 2 轮独立确认），确认确实是多家机场同时连通差，才触发会话重拨判定。
  - 套餐流量使用 ≥ 90%、剩余天数不足 3 天时给出提醒（有恢复轮数/冷却防刷消息）。
- **串行定向洗白（防假阴性与防测速风暴）**：
  - 读取 `/proc/<pid>/stat` 判断 mihomo 内核运行时长；内核刚启动的前 `150` 秒为稳定期，期间暂停告警轮数累积与自动洗白。
  - 触发洗白后由**全局非阻塞文件锁 `HcLock` 保证同一时刻最多只有一家 provider 在做全量健康检查**。
  - 按存活率从低到高串行最多 10 家，每家间隔 20 秒，洗之前重读存活率如果已经恢复到 60% 以上就直接跳过。
  - 常规洗白整场冷却 20 分钟、同一家冷却 25 分钟；内核重启后另有「重启恢复洗白」（每次重启最多 2 轮，间隔 ≥ 10 分钟）。洗白过程只写本地历史记录，不刷推送消息。

### 1.3 出口 IP 观测与分流服务巡检（增强展示，可独立工作）

- **分流出口观测**：通过 `/rules` 与 `/proxies` 解析各策略组当前选中的出口链路；用隐藏组 `_出口探测` 配合本地两个 mixed 监听端口（`127.0.0.1:17891` 走 `_出口探测`，`127.0.0.1:17892` 直连）查询实际出口 IPv4/IPv6。
  - 出口节点切换会记入页面状态（出口 IP 变化提醒默认关闭，避免频繁推送）；缺少 `_出口探测` 或监听端口**不影响核心质检与重拨**，只是页面出口 IP 显示查询中。
- **关键服务巡检**：默认每 30 分钟通过本机 `mixed-port` 代理端口（自动读取生效 YAML 的 `mixed-port`，默认回退 `7893`）巡检 AI(ChatGPT)、Netflix、TikTok、Google、YouTube、GitHub、Steam、Telegram、PikPak、X 十个常用分流服务。
- **页面连通轻测**：在「出口 / 连通」页可对每个网站连续发 10 次请求，第 1 次测首次建连、后 9 次看连接复用后的稳态延迟与抖动，并展示每个服务当前命中的出口节点与出口 IP。也可在页面里添加/隐藏自定义网址（自定义清单保存在浏览器本地 `localStorage`）。

---

## 2. 通知中心：支持自己的密钥，不再强制桥接

通知中心支持三种发送通道，可页面一键切换：

- **微信**：PushPlus（markdown 消息）
- **钉钉**：钉钉群自定义机器人（支持 `SEC` 加签 HMAC-SHA256，校验返回 `errcode=0`）
- **双通道**：同一条通知同时发送到微信和钉钉

### 自有配置优先，可选桥接回退

原版设计是「借用」本机其他插件的配置（短信转发的钉钉配置、微信推送插件的 PushPlus token）。开源版改为**完全独立配置优先 + 可选桥接**：

1. 在页面 **通知中心 → 通知渠道独立配置** 中，直接填入你自己的：
   - **PushPlus Token**
   - **钉钉机器人 Webhook**（只接受官方域名 `https://oapi.dingtalk.com/robot/send...`）
   - **钉钉加签 Secret**（可选）
2. **保存规则安全直观**：
   - 输入框留空点保存 = 不修改该项已保存的值（不会被 5 秒自动刷新清空正在输入的内容）。
   - 完整密钥**不回显**，页面只显示来源、打码值（如 `abcd****wxyz`）和是否已加签。
   - 自有 Token 变更可填新值覆盖；换钉钉机器人时请同步输入新加签 Secret，或勾选「清除已保存的自有钉钉加签 Secret」后保存（适用于未开启加签的机器人）。
   - 「清空自有密钥」按钮可一键清除本插件保存的所有自有密钥。
3. **桥接复用开关（`use_bridge`，默认开启）**：
   - 自有配置为空且开关开启时，才依次查找本机其他来源：钉钉复用 `/etc/unisoc-modem/forward/config.json`（短信转发插件）的 `dingtalk_webhook`/`dingtalk_secret`；PushPlus 复用 `/etc/e5-missed-notify/config.json` 或 UCI `wechatpush.config.pushplus_token`。
   - **关闭该开关 = 完全只用你自己填写的密钥**，不再借用短信转发或微信插件。
4. **密钥文件保护**：所有通道选择与自有密钥统一存放在 `/etc/wan-guard-channel.json`，合并原子写入（切换通道不会抹掉密钥），权限固定 `0600`。
5. 推送请求由守护直接连接外网（绕过本机代理 `ProxyHandler({})`），避免代理会话正卡顿时连告警消息都发不出去。
6. 通知类型独立开关（4 类）与最近 60 条发送历史（文件锁防并发覆盖）：
   - 机场节点存活异常
   - 机场流量 / 到期
   - 服务巡检异常 / 恢复
   - 重拨 / 会话
   - 页面「发送测试消息」按当前选中通道发测试并立即在历史里看到结果。

---

## 3. 安装

### 3.1 下载与解压安装

本仓库已公开，无需登录 GitHub。任选一种方式：

**方式一：路由器直接下载（能直连 GitHub 时）**

```sh
cd /tmp
curl -L -o wan-guard.tar.gz https://github.com/li2819966-ai/mu300-f50-wan-guard/releases/download/v1.0.0/mu300-f50-wan-guard-1.0.0.tar.gz
tar -xzf wan-guard.tar.gz
cd mu300-f50-wan-guard-1.0.0
sh install.sh
```

**方式二：电脑下载后上传到路由器**

1. 在电脑浏览器打开 [Releases 页面](https://github.com/li2819966-ai/mu300-f50-wan-guard/releases) 下载 `mu300-f50-wan-guard-1.0.0.tar.gz`（或 `Source code (tar.gz)`；若用 `Download ZIP` 请先在电脑解压目录）；
2. 用电脑上传：

```bash
scp mu300-f50-wan-guard-1.0.0.tar.gz root@192.168.1.1:/tmp/wan-guard.tar.gz  # IP 替换为你的路由器
```

3. 路由器端解压安装（用 ZIP 则改为解压后的目录路径）：

```sh
cd /tmp
tar -xzf wan-guard.tar.gz
cd mu300-f50-wan-guard-*        # 例如 mu300-f50-wan-guard-1.0.0
sh install.sh
```

缺少依赖时（OpenWrt 25.12 `apk`）：

```sh
apk update && apk add python3 curl
```

或执行 `sh install.sh --install-deps` 自动安装。

**安装脚本不会重启 OpenClash，也不会修改 OpenClash YAML 或规则。** 它会安装文件、补齐 `/www/wan-guard*.json` 指向 `/tmp` 的软链、启用并重启 `wan-guard` 服务；若检测到旧文件会备份到 `/root/mu300-f50-wan-guard-backup/<时间>/`。`/etc/wan-guard-settings.json` 等参数文件只在不存在时创建，重装/升级不会覆盖你的调优值和已存密钥。

### 3.2 准备 OpenClash 探测组与监听端口（重要）

核心重拨质检依赖隐藏选择组 **`_节点探测`**。你的 OpenClash 生效 YAML 里需要有这个组，且它的 `use` 包含各机场 provider（订阅管家默认会同步它）。出口 IP 观测额外需要 `_出口探测` 组和 `listeners`。

**方法一：用本仓库附带工具一键补齐（推荐，先预览后写入）**

```sh
# 1) 只生成预览并用 mihomo 内核做 -t 校验，不改原文件
python3 tools/ensure-probe-config.py

# 2) 确认预览通过后写入（自动备份原 YAML 到 /root/wan-guard-yaml-backup/，不重启）
python3 tools/ensure-probe-config.py --apply

# 如需立即生效重启 OpenClash（也可以在 OpenClash 页面手动重启）
python3 tools/ensure-probe-config.py --apply --restart
```

- 该工具只**新增缺失**的 `_节点探测`、`_出口探测` 组和 `listeners`（`egress-probe` 17891、`egress-direct` 17892），**不会清空你现有的 `proxy-providers`、策略组或规则**。
- 如果 `_节点探测` 组原本不存在、由本工具新建，它的 `use` 会被设为当前 `proxy-providers` 的全部键名；以后增删订阅后注意同步这些组的 `use` 列表。

**方法二：搭配另一个仓库「多订阅管家」自动维护**

如果同时安装了 `mu300-f50-sub-manager`（多订阅管家，同账号下的另一个独立仓库），执行 `uci set openclash.ocsub.ensure_probe_groups=1 && uci commit openclash` 开启联动后，每次订阅管家重建 YAML 时都会自动确保 `_节点探测`、`_出口探测` 和 `17891/17892` 监听存在并同步全部订阅（该参数默认 `0`，订阅管家独立使用时不会自动添加探测组）。仓库 `mu300-f50-sub-manager` 里的 `examples/openclash-multi-sub.example.yaml` 是一份带齐这些配置的完整示例。

**方法三：按 YAML 片段模板手工合并**

打开本仓库 `examples/probe-helpers.template.yaml`，按文件内注释把两个组和两个 `listeners` 合并进当前 YAML（模板已带 `DIRECT` 兜底避免空组校验失败）。改完可用 `clash_meta -t` 先自检再重启 OpenClash。

**方法四：直接参考完整配置模板**

本仓库 `examples/openclash-full-template.yaml` 也内置了 `_节点探测`、`_出口探测` 和 `17891/17892` 监听，自动优选组统一用标准 `url-test`（普通 mihomo 与 Smart 内核均通过 `-t` 校验），适合从零搭建多机场分流。把 `proxy-providers` 里的订阅 URL 和 `secret` 改成你自己的即可使用；若你的自动优选组名是 `智能选择` 而不是 `自动选择`，可在 `/etc/wan-guard-settings.json` 中把 `auto_group` 改为 `"智能选择"`（只影响概览展示，不影响重拨逻辑）。

---

## 4. 使用与配置

### 4.1 页面入口

浏览器先登录 LuCI，然后进入左侧 **VPN → 蜂窝会话质量守护**，或直接访问 `http://<路由器IP>/wan-guard.html`。

页面包含 6 个标签：

- **概览**：当前状态、WAN 状态与运营商 IP、信号 RSRP/RSRQ/SINR、连通性 ping、抽样质检结果、上次重拨详情。
- **巡检**：抽样分层（UDP/IPv6/TCP）与实测节点结果、慢会话判定、服务连通性轻测入口。
- **机场**：各机场存活率卡片与趋势、抽检与洗白状态、存活异常开关、手动刷新/测活。
- **出口 / 连通**：当前默认/手动组选中的出口链路、出口 IPv4/IPv6、十个常见分流服务的状态与 10 连轻测、自定义测试网址管理。
- **通知**：通道切换（微信/钉钉/双通道）、通知渠道独立配置、类型开关、测试消息、发送历史。
- **事件**：守护进程最近 80 条事件时间线（检测异常、跳过重拨原因、重拨成功/失败、洗白记录等）。

命令行自测与状态文件：

```sh
/etc/init.d/wan-guard status
cat /tmp/wan-guard.json | python3 -m json.tool | head -40
cat /tmp/log/wan-guard.log
# 手动命令行跑一轮只读质检并写状态（不重拨）：注意避免与正在运行的守护同时跑
/usr/sbin/wan-guard once
```

### 4.2 参数调优文件 `/etc/wan-guard-settings.json`

无需改代码，直接编辑 `/etc/wan-guard-settings.json`（参考 `examples/wan-guard-settings.example.json`）。守护主循环通过 mtime 自动检测文件变化并热加载；只写你要覆盖的键即可，其余保持代码默认值。文件不存在或某键留空/不存在时使用内置默认。

| JSON 键 | 默认值 | 说明 |
| --- | --- | --- |
| `wan_iface` | `"wan"` | 蜂窝网络接口 UCI 名（`network.<名>`）。F50/MU300 默认是 `wan`；若你的固件叫 `cellular` 等请改这里 |
| `check_interval` | `300` | 会话合格后下一轮质检间隔（秒，范围 60~3600） |
| `confirm_delay` | `45` | 首轮不合格后的复检等待秒数（15~600） |
| `warmup_seconds` | `90` | 开机/重拨后会话静置稳定秒数（15~600） |
| `max_per_incident` | `3` | 单次故障最多连续重拨次数（1~10） |
| `max_per_day` | `6` | 每日重拨上限（1~50） |
| `pass_ratio` | `0.625` | 抽样通过率及格线（0.1~1.0） |
| `probe_group` | `"_节点探测"` | 用于跨机场抽样实测的隐藏组名 |
| `egress_group` | `"_出口探测"` | 用于查出口 IP 的隐藏组名 |
| `select_group` / `auto_group` | `"手动选择"` / `"自动选择"` | 概览展示当前选择的组名（不存在时显示 `-`，不影响重拨） |
| `test_url` | `https://www.gstatic.com/generate_204` | 代理会话测试 URL |
| `domestic_url` | `https://www.baidu.com` | 重拨前的国内直连对照 URL |
| `ping_target` | `223.5.5.5` | WAN ping 目标 |
| `mixed_proxy` | 自动跟随 YAML `mixed-port` | 手动指定形如 `"http://127.0.0.1:7890"`；不写则自动读取生效 YAML 的 `mixed-port` |
| `egress_probe_port` / `egress_direct_port` | `17891` / `17892` | 出口 IP 探测用的本地代理端口（须与 YAML `listeners` 一致） |
| `providers_check_interval` | `60` | 机场 provider 快照巡检间隔（秒） |
| `services_check_interval` | `1800` | 后台关键服务巡检间隔（秒） |

示例：只想把每日重拨上限调成 12 次、接口改成 `cellular`：

```sh
cat > /etc/wan-guard-settings.json <<'EOF'
{
  "wan_iface": "cellular",
  "max_per_day": 12
}
EOF
```

（主循环下一轮即生效；若希望立即重新初始化每日上限显示可执行 `/etc/init.d/wan-guard restart`。）

---

## 5. 升级与卸载

- **升级**：解压新版目录执行 `sh install.sh`。旧程序文件会备份到 `/root/mu300-f50-wan-guard-backup/`，`/etc/wan-guard-settings.json`、`/etc/wan-guard-channel.json`、`/etc/wan-guard-notify.json` 不会被覆盖。
- **卸载**：
  ```sh
  sh uninstall.sh
  ```
  默认停止并禁用守护，删除程序与菜单文件、移除指向 `/tmp/wan-guard*.json` 的软链，但**保留 `/etc/wan-guard-*.json`（调优参数与自有密钥）**，方便以后重装。同时**不会改动 OpenClash YAML，也不会重启 OpenClash**。
  如需连同参数与自有密钥一起删除：
  ```sh
  sh uninstall.sh --purge
  ```

---

## 6. 安全与隐私说明

1. **CGI 已加登录鉴权与防跨站校验**：`/cgi-bin/wan-guard` 仅接受同源 `POST application/json`，要求浏览器带有具备 OpenClash UCI 读权限的 LuCI 会话 Cookie。直接未登录调用会收到 `401`（含中文提示），页面操作时会弹出提示。
2. **状态 JSON 为静态文件**：页面通过 `/www/wan-guard.json` 等软链直接读取 `/tmp` 下的状态文件（uhttpd 默认不对 `/www/*.json` 要求 LuCI 登录）。这些文件包含机场名称、节点 IP 不落地但含节点名/出口 IP、WAN IP、流量与到期统计，不含任何推送密钥或完整订阅链接。**请务必只在可信局域网使用，不要把路由器 80/443 端口映射到公网**；外网查看请通过 VPN 或带认证的反向代理。
3. **推送密钥本地保护**：`/etc/wan-guard-channel.json` 权限 `0600`；接口响应与通知发送历史中不包含完整 Token（错误信息也做了 Token 替换脱敏）。
4. **仓库不含个人敏感信息**：本开源包中的配置默认值均为占位/通用示例，不包含任何个人订阅链接、mihomo secret、PushPlus Token、钉钉 Webhook 或路由器密码。
5. **CRLF 注意**：Windows 上编辑文件后请保持 LF 换行（仓库 `.gitattributes` 已强制 `eol=lf`），否则上传后 shebang 变成 `#!/usr/bin/python3\r` 会导致 CGI/守护无法启动。

## License

MIT License，见 [LICENSE](./LICENSE)。
