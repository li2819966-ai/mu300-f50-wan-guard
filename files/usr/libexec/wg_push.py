#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""蜂窝会话质量守护统一通知模块：PushPlus 微信 / 钉钉机器人 / 双通道。

支持三种来源（自有配置优先）：
1. 本插件独立配置：保存在 /etc/wan-guard-channel.json（权限 0600），页面可配置。
2. 可选桥接复用（use_bridge 默认开启，可关闭）：
   - 钉钉 webhook / 加签密钥复用 MU300 短信转发 /etc/unisoc-modem/forward/config.json
   - PushPlus token 复用 /etc/e5-missed-notify/config.json 或 UCI wechatpush.config.pushplus_token
3. 均未配置时返回未配置状态，不抛异常。

通道选择、通知密钥合并原子保存（切换通道不会清空已保存密钥）。
"""
import base64
import fcntl
import hashlib
import hmac
import json
import os
import re
import subprocess
import time
import urllib.parse
import urllib.request

CHANNEL_FILE = "/etc/wan-guard-channel.json"
CHANNEL_LOCK = "/tmp/wan-guard-channel.lock"
DINGTALK_CFG = "/etc/unisoc-modem/forward/config.json"
PUSHPLUS_CFG = "/etc/e5-missed-notify/config.json"
PUSHPLUS_URL = "https://www.pushplus.plus/send"
HISTORY_FILE = "/tmp/wan-guard-notify-history.json"
HISTORY_LOCK = "/tmp/wan-guard-notify-history.lock"

VALID_CHANNELS = ("pushplus", "dingtalk", "both")
CHANNEL_NAMES = {
    "pushplus": "微信",
    "dingtalk": "钉钉",
    "both": "微信+钉钉",
}
TARGET_NAMES = {
    "pushplus": "微信",
    "dingtalk": "钉钉",
}

# 直连外网推送接口，不走本机代理（代理抖动时不影响告警发出）
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def load_settings():
    try:
        with open(CHANNEL_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _write_locked(cur):
    tmp = "%s.%d.tmp" % (CHANNEL_FILE, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cur, f, ensure_ascii=False, indent=2)
        f.write("\n")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, CHANNEL_FILE)
    try:
        os.chmod(CHANNEL_FILE, 0o600)
    except OSError:
        pass


def save_settings(patch):
    """带文件锁合并保存配置：保留未修改字段（密钥不会因切通道被覆盖）。"""
    if not isinstance(patch, dict):
        raise ValueError("配置格式错误")
    os.makedirs(os.path.dirname(CHANNEL_FILE) or "/", exist_ok=True)
    fd = os.open(CHANNEL_LOCK, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError:
            pass
        cur = load_settings()
        for k, v in patch.items():
            if v is None:
                cur.pop(k, None)
            else:
                cur[k] = v
        cur["updated"] = int(time.time())
        _write_locked(cur)
        return cur
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(fd)


def load_channel():
    ch = str(load_settings().get("channel") or "").strip()
    return ch if ch in VALID_CHANNELS else "pushplus"


def save_channel(ch):
    ch = str(ch or "").strip()
    if ch not in VALID_CHANNELS:
        raise ValueError("invalid channel: %s" % ch)
    save_settings({"channel": ch})
    return ch


def use_bridge():
    return bool(load_settings().get("use_bridge", True))


def target_list(ch=None):
    ch = ch if ch in VALID_CHANNELS else load_channel()
    if ch == "both":
        return ["pushplus", "dingtalk"]
    return [ch]


def channel_label(ch=None):
    ch = ch if ch in VALID_CHANNELS else load_channel()
    return CHANNEL_NAMES.get(ch, ch)


def target_label(target):
    return TARGET_NAMES.get(target, str(target or ""))


def _uci_wechat_token():
    try:
        return subprocess.check_output(
            ["uci", "-q", "get", "wechatpush.config.pushplus_token"], timeout=5
        ).decode("utf-8", "replace").strip()
    except Exception:
        return ""


def pushplus_info():
    """返回 (token, source_key, source_label)。"""
    s = load_settings()
    own = str(s.get("pushplus_token") or "").strip()
    if own:
        return own, "own", "本插件独立配置"
    if bool(s.get("use_bridge", True)):
        try:
            with open(PUSHPLUS_CFG, encoding="utf-8") as f:
                t = (json.load(f).get("pushplus_token") or "").strip()
                if t:
                    return t, "bridge", "复用 e5-missed-notify 配置"
        except Exception:
            pass
        t = _uci_wechat_token()
        if t:
            return t, "bridge", "复用微信推送插件配置"
    return "", "none", "未配置"


def _valid_dingtalk_url(url):
    return bool(url) and url.startswith("https://oapi.dingtalk.com/robot/send") and not re.search(r"\s", url)


def dingtalk_info():
    """返回 (webhook, secret, source_key, source_label)。自有 webhook 对应自有 secret。"""
    s = load_settings()
    own_wh = str(s.get("dingtalk_webhook") or "").strip()
    own_sec = str(s.get("dingtalk_secret") or "").strip()
    if _valid_dingtalk_url(own_wh):
        return own_wh, own_sec, "own", "本插件独立配置"
    if bool(s.get("use_bridge", True)):
        try:
            with open(DINGTALK_CFG, encoding="utf-8") as f:
                d = json.load(f) or {}
            url = str(d.get("dingtalk_webhook") or "").strip()
            secret = str(d.get("dingtalk_secret") or "").strip()
            if _valid_dingtalk_url(url):
                return url, secret, "bridge", "复用短信转发配置"
        except Exception:
            pass
    return "", "", "none", "未配置"


def pushplus_token():
    return pushplus_info()[0]


def dingtalk_cfg():
    info = dingtalk_info()
    return info[0], info[1]


def mask_value(s):
    s = str(s or "")
    if not s:
        return ""
    if len(s) < 9:
        return s[:1] + "****" + s[-1:]
    return s[:4] + "****" + s[-4:]


def mask_webhook(url):
    if not url:
        return ""
    try:
        p = urllib.parse.urlsplit(url)
        q = urllib.parse.parse_qs(p.query)
        tok = (q.get("access_token") or [""])[0]
        if tok:
            base = "%s://%s%s" % (p.scheme, p.netloc, p.path)
            return base + "?access_token=" + mask_value(tok)
    except Exception:
        pass
    return mask_value(url)


def _redact(text):
    out = str(text or "")
    tok = pushplus_token()
    if tok and len(tok) >= 6:
        out = out.replace(tok, "****")
    try:
        qs = urllib.parse.parse_qs(urllib.parse.urlsplit(dingtalk_cfg()[0]).query)
        for wh_tok in qs.get("access_token", []):
            if wh_tok and len(wh_tok) >= 6:
                out = out.replace(wh_tok, "****")
        dsec = str(dingtalk_cfg()[1] or "").strip()
        if dsec and len(dsec) >= 6:
            out = out.replace(dsec, "****")
    except Exception:
        pass
    return out


def channel_status():
    tok, psrc, plbl = pushplus_info()
    wh, sec, dsrc, dlbl = dingtalk_info()
    return {
        "notify_channel": load_channel(),
        "pushplus": {
            "configured": bool(tok),
            "source": psrc,
            "source_label": plbl,
            "masked": mask_value(tok),
        },
        "dingtalk": {
            "configured": bool(wh),
            "source": dsrc,
            "source_label": dlbl,
            "masked": mask_webhook(wh),
            "has_secret": bool(sec),
        },
        "use_bridge": use_bridge(),
    }


def save_credentials(data):
    """校验并保存页面提交的渠道配置；不回显任何完整密钥。返回 channel_status()。"""
    if not isinstance(data, dict):
        raise ValueError("请求格式错误")
    patch = {}

    if data.get("clear_pushplus"):
        patch["pushplus_token"] = None
    else:
        pp = data.get("pushplus_token")
        if pp is not None and str(pp).strip() != "":
            pp = str(pp).strip()
            if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", pp):
                raise ValueError("PushPlus Token 格式不正确（应为 8~80 位字母/数字/下划线/短横线）")
            patch["pushplus_token"] = pp

    clear_dt = bool(data.get("clear_dingtalk"))
    if clear_dt:
        patch["dingtalk_webhook"] = None
        patch["dingtalk_secret"] = None
    else:
        wh = data.get("dingtalk_webhook")
        if wh is not None and str(wh).strip() != "":
            wh = str(wh).strip()
            if not _valid_dingtalk_url(wh):
                raise ValueError("钉钉 Webhook 必须是官方机器人地址：https://oapi.dingtalk.com/robot/send...")
            patch["dingtalk_webhook"] = wh

    if data.get("clear_dingtalk_secret"):
        patch["dingtalk_secret"] = ""
    else:
        sec = data.get("dingtalk_secret")
        if sec is not None and str(sec).strip() != "":
            sec = str(sec).strip()
            if len(sec) > 128 or re.search(r"\s", sec):
                raise ValueError("钉钉加签 Secret 长度不能超过 128 且不能包含空白字符")
            patch["dingtalk_secret"] = sec

    if "use_bridge" in data:
        patch["use_bridge"] = bool(data.get("use_bridge"))

    if patch:
        save_settings(patch)
    return channel_status()


def channel_configured(target):
    if target == "pushplus":
        return bool(pushplus_token())
    if target == "dingtalk":
        return bool(dingtalk_cfg()[0])
    return False


def send_pushplus(title, content, timeout=10):
    token = pushplus_token()
    if not token:
        return False, "未配置 PushPlus token（请在通知中心填写自有 Token 或开启复用）"
    payload = json.dumps(
        {"token": token, "title": title, "content": content, "template": "markdown"},
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        PUSHPLUS_URL, data=payload, headers={"Content-Type": "application/json"}
    )
    with opener.open(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
    try:
        j = json.loads(raw)
        if isinstance(j, dict) and j.get("code") is not None and int(j.get("code")) != 200:
            return False, "PushPlus code=%s %s" % (j.get("code"), _redact(str(j.get("msg") or ""))[:60])
    except ValueError:
        return False, "PushPlus 响应异常: " + _redact(raw[:80])
    return True, "PushPlus code=200 ok"


def send_dingtalk(title, content, timeout=10):
    webhook, secret = dingtalk_cfg()
    if not webhook:
        return False, "未配置钉钉 webhook（请在通知中心填写自有机器人或开启复用短信转发配置）"
    url = webhook
    if secret:
        ts = str(int(time.time() * 1000))
        msg = ("%s\n%s" % (ts, secret)).encode("utf-8")
        digest = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).digest()
        sign = urllib.parse.quote(base64.b64encode(digest).decode("ascii"), safe="")
        sep = "&" if "?" in url else "?"
        url = "%s%stimestamp=%s&sign=%s" % (url, sep, ts, sign)
    body_text = "### %s\n%s" % (str(title)[:80], content)
    payload = json.dumps(
        {"msgtype": "markdown",
         "markdown": {"title": str(title)[:60], "text": body_text}},
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}
    )
    with opener.open(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
    try:
        j = json.loads(raw)
    except ValueError:
        return False, "钉钉响应非 JSON: " + _redact(raw[:80])
    if int(j.get("errcode", -1)) != 0:
        return False, "钉钉 errcode=%s %s" % (j.get("errcode"), str(j.get("errmsg") or "")[:80])
    return True, "钉钉 errcode=0 ok"


def send_one(target, title, content, timeout=10, retries=2):
    fn = send_pushplus if target == "pushplus" else send_dingtalk
    last = ""
    for attempt in range(max(1, int(retries) + 1)):
        try:
            ok, detail = fn(title, content, timeout=timeout)
            if ok:
                return True, detail
            last = detail
        except Exception as ex:
            last = _redact(str(ex))[:120]
        if attempt < int(retries):
            time.sleep(1.2 * (attempt + 1))
    return False, last


def send_all(title, content, channel=None, timeout=10, retries=2):
    """按通道配置发送，返回 [(target, ok, detail), ...]。"""
    results = []
    for target in target_list(channel):
        ok, detail = send_one(target, title, content, timeout=timeout, retries=retries)
        results.append((target, ok, detail))
    return results


def append_history(entry, max_items=60):
    """带文件锁追加通知历史，避免多线程并发覆盖。"""
    history_file = globals().get("HISTORY_FILE") or "/tmp/wan-guard-notify-history.json"
    history_lock = globals().get("HISTORY_LOCK") or "/tmp/wan-guard-notify-history.lock"
    try:
        fd = os.open(history_lock, os.O_CREAT | os.O_RDWR, 0o644)
    except OSError:
        fd = None
    try:
        if fd is not None:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
            except OSError:
                pass
        hist = {"items": []}
        try:
            with open(history_file, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and isinstance(d.get("items"), list):
                hist = d
        except Exception:
            pass
        item = {
            "ts": int(time.time()),
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "kind": str(entry.get("kind") or "other")[:32],
            "title": str(entry.get("title") or "")[:120],
            "status": str(entry.get("status") or "")[:16],
            "detail": _redact(str(entry.get("detail") or ""))[:200],
        }
        ch = str(entry.get("channel") or "").strip()
        if ch:
            item["channel"] = ch[:16]
        hist["items"].insert(0, item)
        hist["items"] = hist["items"][:int(max_items)]
        hist["updated"] = int(time.time())
        tmp = "%s.%d.tmp" % (history_file, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(hist, f, ensure_ascii=False, separators=(",", ":"))
        try:
            os.chmod(tmp, 0o644)
        except OSError:
            pass
        os.replace(tmp, history_file)
    except Exception:
        pass
    finally:
        if fd is not None:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                os.close(fd)
            except OSError:
                pass
