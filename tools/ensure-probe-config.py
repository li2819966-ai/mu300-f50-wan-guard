#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""为 OpenClash(mihomo) YAML 补齐 wan-guard 所需的隐藏探测组与本地出口 listeners。

默认只生成预览到 /tmp/wan-guard-probe-preview.yaml 并做内核 -t 校验，不改原文件。
加 --apply 后才在备份原文件后原子替换；加 --restart 才会重启 OpenClash。

用法：
  python3 tools/ensure-probe-config.py                 # 预览 + 内核校验（不改原配置）
  python3 tools/ensure-probe-config.py --apply          # 应用（自动备份，不重启 OpenClash）
  python3 tools/ensure-probe-config.py --apply --restart
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

RUBY_SCRIPT = r"""
require 'yaml'
cfg, out, prov_group, eg_group, probe_port, direct_port = ARGV
v = YAML.load_file(cfg, aliases: true)
pp = v['proxy-providers'].is_a?(Hash) ? v['proxy-providers'].keys.map(&:to_s) : []
v['proxy-groups'] = [] if !v['proxy-groups'].is_a?(Array)
changed_g = []
[prov_group, eg_group].each do |gn|
  found = v['proxy-groups'].any? { |g| g.is_a?(Hash) && g['name'].to_s == gn }
  unless found
    v['proxy-groups'] << { 'name' => gn, 'type' => 'select', 'hidden' => true, 'proxies' => ['DIRECT'], 'use' => pp.dup }
    changed_g << gn
  end
end
v['listeners'] = [] if !v['listeners'].is_a?(Array)
want = [
  { 'name' => 'egress-probe', 'type' => 'mixed', 'port' => probe_port.to_i, 'listen' => '127.0.0.1', 'proxy' => eg_group },
  { 'name' => 'egress-direct', 'type' => 'mixed', 'port' => direct_port.to_i, 'listen' => '127.0.0.1', 'proxy' => 'DIRECT' }
]
changed_l = []
want.each do |wl|
  found = v['listeners'].any? { |l| l.is_a?(Hash) && l['name'].to_s == wl['name'] }
  unless found
    v['listeners'] << wl
    changed_l << wl['name']
  end
end
File.write(out, YAML.dump(v))
puts "groups_added=#{changed_g.join(',')}"
puts "listeners_added=#{changed_l.join(',')}"
"""


def uci_get(key):
    try:
        p = subprocess.run(['uci', '-q', 'get', key], capture_output=True, text=True, timeout=5)
        return p.stdout.strip() if p.returncode == 0 else ''
    except Exception:
        return ''


def core_bin():
    for p in ('/etc/openclash/clash', '/etc/openclash/core/clash_meta'):
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return ''


def yaml_same(a, b):
    r = subprocess.run(['ruby', '-ryaml', '-e',
                        'puts(YAML.load_file(ARGV[0], aliases: true) == YAML.load_file(ARGV[1], aliases: true))',
                        a, b], capture_output=True, text=True, timeout=60)
    return r.stdout.strip() == 'true'


def main():
    ap = argparse.ArgumentParser(description='补齐 wan-guard 探测组与 listeners')
    ap.add_argument('--config', default='', help='目标 YAML 路径（默认读 openclash.config.config_path）')
    ap.add_argument('--apply', action='store_true', help='实际写入（默认只写预览文件）')
    ap.add_argument('--restart', action='store_true', help='--apply 成功后重启 OpenClash')
    ap.add_argument('--probe-group', default='_节点探测')
    ap.add_argument('--egress-group', default='_出口探测')
    ap.add_argument('--probe-port', type=int, default=17891)
    ap.add_argument('--direct-port', type=int, default=17892)
    args = ap.parse_args()

    cfg = args.config or uci_get('openclash.config.config_path')
    if not cfg or not os.path.isfile(cfg):
        print('找不到目标 YAML：%r（请用 --config 指定）' % cfg, file=sys.stderr)
        return 2

    fd, rb = tempfile.mkstemp(prefix='wg-prepare-', suffix='.rb')
    with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
        f.write(RUBY_SCRIPT)
    fd, out = tempfile.mkstemp(prefix='wg-prepare-out-', suffix='.yaml')
    os.close(fd)
    try:
        p = subprocess.run(['ruby', '-ryaml', '-E', 'UTF-8', rb, cfg, out,
                            args.probe_group, args.egress_group,
                            str(args.probe_port), str(args.direct_port)],
                           capture_output=True, text=True, timeout=60)
        if p.returncode != 0:
            print('Ruby 合并失败: ' + (p.stderr or p.stdout)[-300:], file=sys.stderr)
            return 1
        info = {}
        for line in p.stdout.splitlines():
            if '=' in line:
                k, v = line.split('=', 1)
                info[k] = [x for x in v.split(',') if x]

        unchanged = yaml_same(cfg, out)
        cb = core_bin()
        if cb:
            env = os.environ.copy()
            env['SAFE_PATHS'] = '/etc/openclash:/usr/share/openclash:/www:/etc/ssl'
            t = subprocess.run([cb, '-d', '/etc/openclash', '-t', '-f', out],
                               capture_output=True, text=True, env=env, timeout=120)
            if t.returncode != 0:
                print('内核 -t 校验失败（未修改原文件）:\n' + (t.stderr or t.stdout)[-600:], file=sys.stderr)
                return 1
        else:
            print('警告：未找到 mihomo 内核二进制，跳过 -t 校验。', file=sys.stderr)

        if not args.apply:
            shutil.copyfile(out, '/tmp/wan-guard-probe-preview.yaml')
            print('预览文件: /tmp/wan-guard-probe-preview.yaml')
            print('新增组:', info.get('groups_added', []), '新增监听:', info.get('listeners_added', []))
            print('YAML 是否有变化:', not unchanged, '（未写入原文件；确认无误后加 --apply）')
            return 0

        if unchanged:
            print('配置已包含所需探测组与监听端口，无需修改。')
            return 0
        bdir = '/root/wan-guard-yaml-backup'
        os.makedirs(bdir, exist_ok=True)
        shutil.copyfile(cfg, os.path.join(bdir, '%s.%s.bak' % (os.path.basename(cfg), time.strftime('%Y%m%d-%H%M%S'))))
        tmp = cfg + '.wan-guard-prep.tmp'
        shutil.copyfile(out, tmp)
        os.chmod(tmp, 0o644)
        os.replace(tmp, cfg)
        print('已写入 %s（新增组: %s，新增监听: %s）' % (cfg, info.get('groups_added'), info.get('listeners_added')))
        if args.restart:
            print('正在重启 OpenClash…')
            subprocess.run(['/etc/init.d/openclash', 'restart'], timeout=240)
        else:
            print('未重启 OpenClash。请在 OpenClash 页面重启服务，或重新运行加 --restart。')
        return 0
    finally:
        for x in (rb, out):
            try:
                os.unlink(x)
            except OSError:
                pass


if __name__ == '__main__':
    sys.exit(main())
