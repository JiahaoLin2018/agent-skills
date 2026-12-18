#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VPS 四节点一键部署与调优脚本（v3 标准全栈版）
自动完成：
  1. 安装 3x-ui 并自动初始化标准 VLESS-Reality 入站 + 默认客户端（已有入站自动跳过）
  2. 跨国高延迟内核调优（BBR + fq/mq + 32MB 缓冲 + initcwnd 32 + 持久化 systemd）
  3. 部署 Hysteria 2（UDP 443 + 20000-50000 端口跳跃 + acme.sh Let's Encrypt 真证书或自签兜底）
  4. 部署日本家宽裸机网关（vpngate-gw + VLESS+WS+TLS 1.3 加密入口 + 30m 实测收割 + 1m watchdog，后端仅绑定 127.0.0.1 零裸 SS 暴露）
  5. 部署/更新 Clash 四节点统一订阅服务（原生 HTTP + HTTPS TLS 1.3 双监听，自动包含 HY2 + Reality + 日本家宽自动池 + 日本家宽钉死）

常用法:
  python3 full_deploy.py --hy2-domain hy.example.com        # 全新 VPS 标准四节点全流程部署（真证书）
  python3 full_deploy.py --hy2-self-signed                  # 无域名时自签证书标准四节点部署
  python3 full_deploy.py --only-jp                          # 为已有 VPS 补装/更新日本家宽网关 + 四节点订阅
  python3 full_deploy.py --only-sub                         # 仅更新订阅服务（保留原端口与配置）
"""

import argparse
import base64
import getpass
import os
import random
import re
import shlex
import sys
import time

try:
    import paramiko
except ImportError:
    print('❌ 缺少依赖 paramiko，请先执行: pip3 install paramiko')
    sys.exit(1)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REMOTE_DIR = '/opt/sub-server'
SERVICE_FILE = '/etc/systemd/system/sub-server.service'
BACKUP_ROOT = '/root/vpn-backups'

SYSCTL_TUNE_CONF = """\
# High-BDP (~200ms RTT) & lossy cross-border link tuning
net.core.default_qdisc = fq
net.ipv4.tcp_congestion_control = bbr

net.core.rmem_default = 262144
net.core.wmem_default = 262144
net.core.rmem_max = 33554432
net.core.wmem_max = 33554432
net.core.optmem_max = 262144
net.ipv4.tcp_rmem = 4096 262144 33554432
net.ipv4.tcp_wmem = 4096 262144 33554432
net.ipv4.udp_rmem_min = 16384
net.ipv4.udp_wmem_min = 16384

net.ipv4.tcp_fastopen = 3
net.ipv4.tcp_slow_start_after_idle = 0
net.ipv4.tcp_mtu_probing = 2
net.ipv4.tcp_notsent_lowat = 1048576
net.ipv4.tcp_sack = 1
net.ipv4.tcp_dsack = 1
net.ipv4.tcp_reordering = 16
net.ipv4.tcp_ecn = 0
net.ipv4.tcp_tw_reuse = 1
net.ipv4.tcp_fin_timeout = 15
net.ipv4.tcp_keepalive_time = 600
net.ipv4.tcp_keepalive_intvl = 30
net.ipv4.tcp_keepalive_probes = 5

net.core.netdev_max_backlog = 16384
net.core.somaxconn = 4096
net.ipv4.tcp_max_syn_backlog = 4096
net.ipv4.ip_local_port_range = 10240 65000
vm.swappiness = 10
"""


def parse_args():
    parser = argparse.ArgumentParser(
        description='VPS 四节点一键部署：3x-ui (VLESS-Reality) + 内核调优 + Hysteria2 + 日本家宽网关(自动池+钉死) + Clash 四节点统一订阅'
    )
    parser.add_argument('--host', help='服务器 IP 或域名')
    parser.add_argument('--port', type=int, help='SSH 端口（默认 22）')
    parser.add_argument('--user', help='SSH 用户名（默认 root）')
    parser.add_argument('--key', help='SSH 私钥路径（可选）')
    parser.add_argument('--password-file', help='从文件读取 SSH 密码（避免命令行泄露密码）')
    parser.add_argument('--only-sub', action='store_true', help='仅更新订阅服务（跳过 3x-ui、调优、HY2 与日本家宽网关）')
    parser.add_argument('--only-hy2', action='store_true', help='仅部署/更新 HY2 + 调优 + 订阅服务（不动 3x-ui 入站与日本家宽网关）')
    parser.add_argument('--only-jp', action='store_true', help='仅部署/更新日本家宽网关 + 统一四节点订阅服务（不动 3x-ui、调优与 HY2）')
    parser.add_argument('--new-port', action='store_true', help='强制重新生成随机 HTTP 与 HTTPS 订阅端口（默认复用已有端口）')
    parser.add_argument('--new-tls-port', action='store_true', help='仅强制重新生成新的 5 位随机 HTTPS 订阅端口（保留原 HTTP 端口）')
    parser.add_argument('--hy2-domain', help='Hysteria2 绑定的海外二级域名（启用 Let\'s Encrypt 真证书、HTTPS 订阅与日本家宽加密入口）')
    parser.add_argument('--hy2-email', help='ACME 证书申请邮箱（默认 ops@<主域名>）')
    parser.add_argument('--hy2-self-signed', action='store_true', help='无域名时使用自签证书部署 Hysteria2 与日本家宽加密入口')
    parser.add_argument('--hy2-ports', default='20000-50000', help='HY2 UDP 端口跳跃范围（默认 20000-50000，设空字符串关闭）')
    parser.add_argument('--jp-edge-port', type=int, default=2083, help='日本家宽 VLESS+WS+TLS 加密入口端口（默认 2083）')
    parser.add_argument('--tls-port', type=int, default=0, help='指定 HTTPS TLS 1.3 订阅端口（默认 0=自动复用已有或随机生成 5 位端口；设 -1 关闭）')
    parser.add_argument('--keep-xui-sub', action='store_true', help='保留 3x-ui 原生订阅设置（默认自动收拢至 127.0.0.1:2097 并将 subURI 指向本服务）')
    parser.add_argument('--skip-hy2', action='store_true', help='跳过 Hysteria2 部署（紧急排障用）')
    parser.add_argument('--skip-jp', action='store_true', help='跳过日本家宽网关部署（默认必装，仅紧急排障用）')
    parser.add_argument('--sni', default='www.apple.com', help='新 VPS 自动初始化 VLESS-Reality 的默认 SNI（默认 www.apple.com）')
    return parser.parse_args()


def prompt_ssh_info(args):
    """获取 SSH 连接信息（命令行参数优先，缺失项交互提示）"""
    if not args.host:
        print('\n请输入 VPS SSH 连接信息:')
        print('(直接回车使用默认值；若使用本机 SSH 密钥登录，密码留空即可)\n')

    host = args.host or input('  服务器 IP [必填]: ').strip()
    if not host:
        print('  ❌ 服务器 IP 不能为空')
        sys.exit(1)

    port = args.port or int(input('  SSH 端口 [22]: ').strip() or '22')
    user = args.user or (input('  用户名 [root]: ').strip() or 'root')
    key_file = os.path.expanduser(args.key) if args.key else None

    password = ''
    if args.password_file:
        with open(os.path.expanduser(args.password_file), encoding='utf-8') as f:
            password = f.read().strip()
    elif not key_file:
        password = getpass.getpass('  密码 [留空则尝试 SSH 密钥]: ').strip()

    return {
        'VPS_HOST': host,
        'VPS_SSH_PORT': int(port),
        'VPS_USER': user,
        'VPS_PASSWORD': password,
        'VPS_KEY_FILE': key_file,
    }


def connect_ssh(ssh_info):
    """建立 SSH 连接（支持密码与密钥认证）"""
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    connect_kwargs = {
        'hostname': ssh_info['VPS_HOST'],
        'port': ssh_info['VPS_SSH_PORT'],
        'username': ssh_info['VPS_USER'],
        'timeout': 15,
    }
    if ssh_info['VPS_KEY_FILE']:
        connect_kwargs['key_filename'] = ssh_info['VPS_KEY_FILE']
        connect_kwargs['look_for_keys'] = False
    elif ssh_info['VPS_PASSWORD']:
        connect_kwargs['password'] = ssh_info['VPS_PASSWORD']
        connect_kwargs['look_for_keys'] = False
    else:
        connect_kwargs['look_for_keys'] = True
        connect_kwargs['allow_agent'] = True

    client.connect(**connect_kwargs)
    return client


def run(client, cmd, desc=None, timeout=120, check=False, silent=False):
    """执行远程命令"""
    if desc and not silent:
        print(f'  [{desc}]')
    _, stdout, stderr = client.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode('utf-8', errors='ignore').strip()
    err = stderr.read().decode('utf-8', errors='ignore').strip()

    if out and not silent:
        for line in out.splitlines()[:20]:
            print(f'    {line}')
    if check and err and 'warning' not in err.lower() and not silent:
        for line in err.splitlines()[:10]:
            print(f'    [err] {line}')
    return out


def upload_text(client, remote_path, text, mode='644'):
    """通过 base64 安全写入远程文件，避免 shell 转义问题"""
    b64 = base64.b64encode(text.encode('utf-8')).decode('ascii')
    parent = os.path.dirname(remote_path)
    cmd = (
        f'mkdir -p {shlex.quote(parent)} && '
        f'echo {shlex.quote(b64)} | base64 -d > {shlex.quote(remote_path)} && '
        f'chmod {shlex.quote(mode)} {shlex.quote(remote_path)}'
    )
    run(client, cmd, silent=True)


def parse_kv_config(raw_text):
    """解析 KEY=VALUE 格式的远程配置文本"""
    config = {}
    for line in raw_text.splitlines():
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            k, _, v = line.partition('=')
            config[k.strip()] = v.strip()
    return config


def pick_available_port(client, exclude=None):
    """生成在远程服务器上未被占用的 5 位随机端口（10000-65535）"""
    used_raw = run(client, "ss -tlnH 2>/dev/null | awk '{print $4}'", timeout=10, silent=True)
    used_ports = {int(p) for p in (exclude or []) if str(p).isdigit()}
    for token in used_raw.splitlines():
        match = re.search(r':(\d+)$', token.strip())
        if match:
            used_ports.add(int(match.group(1)))

    for _ in range(80):
        candidate = random.randint(10000, 65535)
        if candidate not in used_ports:
            return str(candidate)
    return str(random.randint(10000, 65535))


def detect_os(client):
    """检测操作系统类型"""
    out = run(client, 'cat /etc/os-release 2>/dev/null | head -5', timeout=10, silent=True).lower()
    if 'debian' in out or 'ubuntu' in out:
        return 'debian'
    if any(k in out for k in ('centos', 'rhel', 'rocky', 'almalinux')):
        return 'centos'
    return 'debian'


def detect_db_path(client):
    """自动检测 3x-ui SQLite 数据库路径"""
    default_db = '/etc/x-ui/x-ui.db'
    if run(client, f'test -f {default_db} && echo OK', silent=True) == 'OK':
        return default_db
    alt_db = run(client, 'find /etc/x-ui /usr/local/x-ui -name "x-ui.db" 2>/dev/null | head -1', silent=True)
    return alt_db.strip() or default_db


def backup_vps_state(client, db_path):
    """在任何修改前备份 x-ui.db、sub-server、日本家宽网关状态与 sysctl 配置"""
    ts = time.strftime('%Y%m%d-%H%M%S')
    bdir = f'{BACKUP_ROOT}/{ts}'
    run(
        client,
        f'mkdir -p {shlex.quote(bdir)} && '
        f'(test -f {shlex.quote(db_path)} && cp -a {shlex.quote(db_path)} {shlex.quote(bdir)}/x-ui.db || true) && '
        f'(test -d {REMOTE_DIR} && cp -a {REMOTE_DIR} {shlex.quote(bdir)}/sub-server || true) && '
        f'(test -f /opt/vpngate-gw/edge/secrets.json && cp -a /opt/vpngate-gw/edge/secrets.json {shlex.quote(bdir)}/jp-edge-secrets.json || true) && '
        f'(test -f /opt/vpngate-gw/harvest_state.json && cp -a /opt/vpngate-gw/harvest_state.json {shlex.quote(bdir)}/ || true) && '
        f'(test -f /etc/sysctl.d/99-xui-tune.conf && cp -a /etc/sysctl.d/99-xui-tune.conf {shlex.quote(bdir)}/ || true)',
        silent=True,
    )
    print(f'  ✅ 已备份当前配置至 {bdir}')
    return bdir


def open_firewall_port(client, port_spec, proto='tcp'):
    """兼容 ufw / firewalld / iptables 放行单端口或端口范围（如 20000:50000）"""
    has_ufw = run(client, 'which ufw 2>/dev/null', silent=True)
    if has_ufw.strip():
        run(client, f'ufw allow {port_spec}/{proto} comment "VPN" 2>/dev/null', silent=True)
        return

    has_firewalld = run(client, 'systemctl is-active firewalld 2>/dev/null', silent=True)
    if has_firewalld.strip() == 'active':
        fw_spec = port_spec.replace(':', '-')
        run(client, f'firewall-cmd --permanent --add-port={fw_spec}/{proto} && firewall-cmd --reload', silent=True)
        return

    run(
        client,
        f'iptables -C INPUT -p {proto} --dport {port_spec} -j ACCEPT 2>/dev/null || '
        f'iptables -I INPUT -p {proto} --dport {port_spec} -j ACCEPT',
        silent=True,
    )


# ────────────────────────────────────────────────
# 步骤 1：3x-ui 安装与默认 VLESS-Reality 入站初始化
# ────────────────────────────────────────────────

def install_3xui(client):
    """安装 3x-ui"""
    print('\n' + '=' * 55)
    print('  [1/5] 检查/安装 3x-ui')
    print('=' * 55)

    status = run(client, 'systemctl is-active x-ui 2>/dev/null || echo "NOT_INSTALLED"', silent=True)
    if status.strip() == 'active':
        print('  ✅ 3x-ui 已安装且运行中，跳过安装')
        return True

    has_xui = run(client, 'which x-ui 2>/dev/null || echo "NO"', silent=True)
    if 'x-ui' in has_xui:
        print('  3x-ui 已安装，尝试启动...')
        run(client, 'systemctl start x-ui', timeout=30)
        time.sleep(3)
        if run(client, 'systemctl is-active x-ui 2>/dev/null', silent=True) == 'active':
            print('  ✅ 3x-ui 启动成功')
            return True

    print('  正在安装 3x-ui，请耐心等待（约 2-5 分钟）...')
    install_cmd = 'bash <(curl -Ls https://raw.githubusercontent.com/MHSanaei/3x-ui/master/install.sh)'
    run(client, f'yes "" | {install_cmd}', desc='下载并安装 3x-ui', timeout=600, check=True)
    time.sleep(5)

    if run(client, 'systemctl is-active x-ui 2>/dev/null', silent=True) == 'active':
        print('  ✅ 3x-ui 安装成功')
        return True

    print('  ⚠️ 3x-ui 安装可能需要交互，请手动执行：')
    print('     bash <(curl -Ls https://raw.githubusercontent.com/MHSanaei/3x-ui/master/install.sh)')
    return False


def ensure_default_vless_inbound(client, db_path, sni='www.apple.com'):
    """若 3x-ui 尚无启用的 VLESS-Reality 入站，自动初始化标准入站 + 1 个默认客户端（已有则 0 修改）"""
    check_py = (
        "import sqlite3, json, sys\n"
        "conn = sqlite3.connect(sys.argv[1])\n"
        "c = conn.cursor()\n"
        "c.execute(\"SELECT id, remark, port, settings FROM inbounds WHERE protocol='vless' AND enable=1\")\n"
        "found = 0\n"
        "for r in c.fetchall():\n"
        "    clients = json.loads(r[3] or '{}').get('clients', [])\n"
        "    print(f'EXISTING|{r[0]}|{r[1]}|{r[2]}|{len(clients)}')\n"
        "    found += 1\n"
        "if not found:\n"
        "    print('NONE')\n"
        "conn.close()\n"
    )
    out = run(client, f'python3 -c {shlex.quote(check_py)} {shlex.quote(db_path)} 2>/dev/null', silent=True)
    if out and not out.startswith('NONE'):
        for line in out.splitlines():
            if line.startswith('EXISTING|'):
                _, iid, remark, port, cnt = line.split('|', 4)
                print(f'  ✅ 已存在 VLESS-Reality 入站 (ID={iid}, {remark}, 端口 {port}, {cnt} 个客户端)，保持原样 0 影响')
        return False

    print('  未检测到 VLESS-Reality 入站，正在自动初始化标准入站与默认客户端...')
    init_py = r"""
import json, os, secrets, sqlite3, subprocess, sys, uuid

db_path, sni = sys.argv[1], sys.argv[2]

# 1. 调用 3x-ui 自带 xray 生成标准 Reality x25519 密钥对
xray_bin = None
for cand in ('/usr/local/x-ui/bin/xray-linux-amd64', '/usr/local/x-ui/bin/xray-linux-arm64'):
    if os.path.isfile(cand):
        xray_bin = cand
        break
if not xray_bin:
    raise RuntimeError('未找到 xray 二进制文件，无法生成 Reality 密钥')

out = subprocess.check_output([xray_bin, 'x25519'], text=True)
priv_key = pub_key = ''
for line in out.splitlines():
    if ':' not in line:
        continue
    k, v = line.split(':', 1)
    kl = k.strip().lower()
    val = v.strip()
    if kl in ('privatekey', 'private key'):
        priv_key = val
    elif kl in ('password', 'publickey', 'public key'):
        pub_key = val

if not (priv_key and pub_key):
    raise RuntimeError(f'解析 xray x25519 输出失败: {out}')

# 2. 生成 8 个随机长度 ShortID + 默认客户端 (含 UUID、email、subId、xtls-rprx-vision)
short_ids = [secrets.token_hex(n) for n in (7, 1, 4, 2, 5, 6, 4, 3)]
client_uuid = str(uuid.uuid4())
client_email = 'init_' + secrets.token_hex(3)
client_sub_id = secrets.token_hex(8)

settings = {
    'clients': [{
        'id': client_uuid,
        'flow': 'xtls-rprx-vision',
        'email': client_email,
        'limitIp': 0,
        'totalGB': 0,
        'expiryTime': 0,
        'enable': True,
        'tgId': '',
        'subId': client_sub_id,
        'comment': 'default-client',
        'reset': 0,
    }],
    'decryption': 'none',
    'encryption': 'none',
    'fallbacks': [],
}

stream_settings = {
    'network': 'tcp',
    'security': 'reality',
    'externalProxy': [],
    'realitySettings': {
        'show': False,
        'xver': 0,
        'target': f'{sni}:443',
        'dest': f'{sni}:443',
        'serverNames': [sni],
        'privateKey': priv_key,
        'minClientVer': '',
        'maxClientVer': '',
        'maxTimediff': 0,
        'shortIds': short_ids,
        'settings': {
            'publicKey': pub_key,
            'fingerprint': 'chrome',
            'serverName': '',
            'spiderX': '/',
        },
    },
    'tcpSettings': {
        'acceptProxyProtocol': False,
        'header': {'type': 'none'},
    },
}

sniffing = {
    'enabled': True,
    'destOverride': ['http', 'tls', 'quic', 'fakedns'],
    'metadataOnly': False,
    'routeOnly': False,
}

conn = sqlite3.connect(db_path)
c = conn.cursor()
c.execute('SELECT id FROM users ORDER BY id LIMIT 1')
row = c.fetchone()
user_id = row[0] if row else 1

tag = 'inbound-443'
c.execute('''
    INSERT INTO inbounds (
        user_id, up, down, total, all_time, remark, enable, expiry_time,
        traffic_reset, last_traffic_reset_time, listen, port, protocol,
        settings, stream_settings, tag, sniffing
    ) VALUES (?, 0, 0, 0, 0, 'VLESS-Reality', 1, 0, 'never', 0, '', 443, 'vless', ?, ?, ?, ?)
''', (user_id, json.dumps(settings), json.dumps(stream_settings), tag, json.dumps(sniffing)))
inbound_id = c.lastrowid

c.execute('''
    INSERT INTO client_traffics (
        inbound_id, enable, email, up, down, all_time, expiry_time, total, reset, last_online
    ) VALUES (?, 1, ?, 0, 0, 0, 0, 0, 0, 0)
''', (inbound_id, client_email))

conn.commit()
conn.close()
print(f'CREATED|{inbound_id}|{client_email}|{client_sub_id}')
"""
    res = run(
        client,
        f'python3 -c {shlex.quote(init_py)} {shlex.quote(db_path)} {shlex.quote(sni)}',
        timeout=30,
        silent=True,
    )
    if res.startswith('CREATED|'):
        _, iid, email, sub_id = res.split('|', 3)
        open_firewall_port(client, '443', 'tcp')
        run(client, 'systemctl restart x-ui', timeout=30, silent=True)
        time.sleep(2)
        print(f'  ✅ 已自动创建 VLESS-Reality 入站 (ID={iid}, TCP 443, SNI={sni})')
        print(f'  ✅ 已初始化默认客户端: {email} (subId={sub_id})')
        return True

    print(f'  ⚠️ 自动初始化入站失败（请手动在 3x-ui 面板创建）: {res}')
    return False


# ────────────────────────────────────────────────
# 步骤 2：内核、Qdisc、路由与 Swap 调优（参考 vpn-speed-harden）
# ────────────────────────────────────────────────

def _kernel_supports_bbr(kernel_str):
    match = re.match(r'^(\d+)\.(\d+)', kernel_str.strip())
    if not match:
        return True
    return (int(match.group(1)), int(match.group(2))) >= (4, 9)


def make_net_tune_script(hy2_ports='20000-50000'):
    """生成持久化的 qdisc + 路由 initcwnd + HY2 UDP 端口跳跃脚本（原生支持 nftables 与 iptables）"""
    hop_block = ''
    if hy2_ports:
        nft_range = hy2_ports.replace(':', '-')
        ipt_range = hy2_ports.replace('-', ':')
        hop_block = f"""
# Hysteria2 UDP 端口跳跃 ({nft_range} -> 443)，优先使用 nftables (Debian 12/13 原生)，回退 iptables
if command -v nft >/dev/null 2>&1; then
    nft delete table inet hy2_hopping 2>/dev/null || true
    nft -f - <<EOF
table inet hy2_hopping {{
    chain prerouting {{
        type nat hook prerouting priority dstnat; policy accept;
        iifname "$NIC" udp dport {nft_range} counter redirect to :443
    }}
}}
EOF
elif command -v iptables >/dev/null 2>&1; then
    iptables -t nat -C PREROUTING -i "$NIC" -p udp --dport {ipt_range} -j REDIRECT --to-ports 443 2>/dev/null || \\
        iptables -t nat -A PREROUTING -i "$NIC" -p udp --dport {ipt_range} -j REDIRECT --to-ports 443
    if command -v ip6tables >/dev/null 2>&1; then
        ip6tables -t nat -C PREROUTING -i "$NIC" -p udp --dport {ipt_range} -j REDIRECT --to-ports 443 2>/dev/null || \\
            ip6tables -t nat -A PREROUTING -i "$NIC" -p udp --dport {ipt_range} -j REDIRECT --to-ports 443
    fi
fi
"""

    return f"""#!/bin/sh
set -e
NIC=$(ip route show default | awk '/default/ {{print $5; exit}}')
[ -n "$NIC" ] || exit 0

# 自动适配多队列 (mq) 与单队列 (fq)，避免在 1vCPU KVM 上报错
TXQ=$(ls -d /sys/class/net/"$NIC"/queues/tx-* 2>/dev/null | wc -l)
if [ "$TXQ" -gt 1 ]; then
    tc qdisc replace dev "$NIC" root mq 2>/dev/null || tc qdisc replace dev "$NIC" root fq || true
else
    tc qdisc replace dev "$NIC" root fq 2>/dev/null || true
fi

# 原子更新默认路由初始拥塞窗口（加速跨国高延迟首包握手）
DEF_ROUTE=$(ip route show default dev "$NIC" | head -n 1)
if [ -n "$DEF_ROUTE" ]; then
    # 移除已有的 initcwnd/initrwnd 避免重复参数
    CLEAN_ROUTE=$(echo "$DEF_ROUTE" | sed -E 's/ initcwnd [0-9]+//g; s/ initrwnd [0-9]+//g')
    ip route change $CLEAN_ROUTE initcwnd 32 initrwnd 32 2>/dev/null || true
fi
{hop_block}
"""


def make_net_tune_service():
    return """\
[Unit]
Description=Apply BBR fq/mq qdisc, initcwnd, and Hysteria2 UDP port hopping
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/net-tune-vpn.sh
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
"""


def tune_kernel_and_network(client, hy2_ports='20000-50000'):
    """零断线应用 BBR + fq + 32MB 缓冲 + initcwnd 32 + 持久化端口跳跃 + 2GB Swap 保护"""
    print('\n' + '=' * 55)
    print('  [2/5] 内核与网络调优 (BBR + fq + 跨国高延迟优化)')
    print('=' * 55)

    kernel = run(client, 'uname -r', silent=True)
    print(f'  内核版本: {kernel}')
    if not _kernel_supports_bbr(kernel):
        print('  ⚠️ 内核版本低于 4.9，跳过 BBR 调优')
        return False

    upload_text(client, '/etc/sysctl.d/99-xui-tune.conf', SYSCTL_TUNE_CONF, mode='644')
    run(client, 'sysctl -p /etc/sysctl.d/99-xui-tune.conf >/dev/null 2>&1 || sysctl --system >/dev/null 2>&1', silent=True)

    # 持久化 qdisc + initcwnd + UDP 端口跳跃
    upload_text(client, '/usr/local/sbin/net-tune-vpn.sh', make_net_tune_script(hy2_ports), mode='755')
    upload_text(client, '/etc/systemd/system/net-tune-vpn.service', make_net_tune_service(), mode='644')
    run(client, 'systemctl daemon-reload && systemctl enable --now net-tune-vpn.service && systemctl restart net-tune-vpn.service', silent=True)

    # 低内存 VPS (<=2GB) 自动检查并启用 2GB Swap 保护（防 OOM 强杀，需系统盘剩余 >=4GB）
    mem_check = run(
        client,
        "awk '/MemTotal/{m=$2} /SwapTotal/{s=$2} END{print int(m/1024), int(s/1024)}' /proc/meminfo",
        silent=True,
    )
    disk_avail_mb = run(client, "df -m / | awk 'NR==2{print $4}'", silent=True)
    parts = mem_check.split()
    if len(parts) == 2 and int(parts[0]) <= 2500 and int(parts[1]) < 1024:
        if disk_avail_mb.isdigit() and int(disk_avail_mb) >= 4096:
            print('  检测到小内存 (<=2GB) 无足够 Swap，创建 2GB /swapfile...')
            run(
                client,
                'if [ ! -f /swapfile ]; then '
                '(fallocate -l 2G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none) && '
                'chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile && '
                '(grep -q "^/swapfile " /etc/fstab || echo "/swapfile none swap sw 0 0" >> /etc/fstab); '
                'fi',
                silent=True,
            )
        else:
            print(f'  ⚠️ 系统盘剩余空间不足 4GB ({disk_avail_mb}MB)，跳过自动创建 2GB /swapfile')

    bbr = run(client, 'sysctl -n net.ipv4.tcp_congestion_control 2>/dev/null', silent=True)
    qdisc = run(client, 'NIC=$(ip route show default | awk \'/default/{print $5;exit}\'); tc qdisc show dev "$NIC" | head -n 1', silent=True)
    print(f'  ✅ 拥塞控制: {bbr}')
    print(f'  ✅ 队列调度: {qdisc}')
    return 'bbr' in bbr.lower()


# ────────────────────────────────────────────────
# 步骤 3：Hysteria 2 部署（ACME 真证书 / 自签证书 + UDP 端口跳跃）
# ────────────────────────────────────────────────

def issue_acme_cert(client, domain, email=None):
    """通过 acme.sh --standalone (TCP 80) 申请 Let's Encrypt ECDSA P-256 证书"""
    if not email:
        parts = domain.split('.')
        root = '.'.join(parts[-2:]) if len(parts) >= 2 else domain
        email = f'ops@{root}'

    # 确保 socat 已安装（兼容 Debian/Ubuntu 与 CentOS/Rocky/Alma）
    if not run(client, 'which socat 2>/dev/null', silent=True):
        print('  安装 socat...')
        run(
            client,
            'if command -v apt-get >/dev/null 2>&1; then '
            'apt-get -o Acquire::ForceIPv4=true update -qq && apt-get -o Acquire::ForceIPv4=true install -y -qq socat; '
            'elif command -v dnf >/dev/null 2>&1; then dnf install -y -q socat; '
            'elif command -v yum >/dev/null 2>&1; then yum install -y -q socat; fi',
            timeout=120,
            silent=True,
        )

    if run(client, 'test -x /root/.acme.sh/acme.sh && echo OK', silent=True) != 'OK':
        print('  安装 acme.sh...')
        run(client, f'curl -4 -fsSL https://get.acme.sh | sh -s email={shlex.quote(email)}', timeout=120, silent=True)

    run(client, '/root/.acme.sh/acme.sh --set-default-ca --server letsencrypt', silent=True)
    open_firewall_port(client, '80', 'tcp')

    cert_dir = f'/etc/ssl/{domain}'
    fullchain = f'{cert_dir}/fullchain.pem'
    privkey = f'{cert_dir}/privkey.pem'

    if run(client, f'test -s {shlex.quote(fullchain)} && test -s {shlex.quote(privkey)} && echo OK', silent=True) != 'OK':
        print(f'  申请 Let\'s Encrypt ECDSA 证书 ({domain})...')
        issue_out = run(
            client,
            f'/root/.acme.sh/acme.sh --issue -d {shlex.quote(domain)} --standalone --keylength ec-384',
            timeout=180,
            check=True,
        )
        if 'Cert success' not in issue_out and run(
            client, f'test -d /root/.acme.sh/{shlex.quote(domain)}_ecc && echo OK', silent=True
        ) != 'OK':
            print('  ❌ ACME 证书申请失败，请检查域名 A 记录是否已直指本机 IP 且 80 端口可达')
            return None, None

    reload_cmd = (
        f'mkdir -p /etc/hysteria && '
        f'cp {fullchain} /etc/hysteria/server.crt && '
        f'cp {privkey} /etc/hysteria/server.key && '
        f'chown hysteria:hysteria /etc/hysteria/server.crt /etc/hysteria/server.key && '
        f'chmod 644 /etc/hysteria/server.crt && chmod 600 /etc/hysteria/server.key && '
        f'(systemctl is-active --quiet hysteria-server && systemctl restart hysteria-server || true) && '
        f'(systemctl is-active --quiet sub-server && systemctl restart sub-server || true)'
    )
    run(client, f'mkdir -p {shlex.quote(cert_dir)} /etc/hysteria', silent=True)
    run(
        client,
        f'/root/.acme.sh/acme.sh --install-cert -d {shlex.quote(domain)} --ecc '
        f'--fullchain-file {shlex.quote(fullchain)} '
        f'--key-file {shlex.quote(privkey)} '
        f'--reloadcmd {shlex.quote(reload_cmd)}',
        timeout=60,
        silent=True,
    )

    if run(client, f'test -s {shlex.quote(fullchain)} && test -s /etc/hysteria/server.crt && echo OK', silent=True) == 'OK':
        print(f'  ✅ Let\'s Encrypt 真证书已就绪并配置自动续签: {fullchain}')
        return fullchain, privkey
    return None, None


def issue_self_signed_cert(client, sni='bing.com'):
    """生成自签 ECDSA 证书（无域名时兜底）"""
    print(f'  生成 Hysteria2 自签证书 (CN={sni})...')
    run(
        client,
        f'mkdir -p /etc/hysteria && '
        f'openssl req -x509 -nodes -newkey ec:<(openssl ecparam -name prime256v1) '
        f'-keyout /etc/hysteria/server.key -out /etc/hysteria/server.crt '
        f'-subj "/CN={sni}" -days 3650 2>/dev/null && '
        f'chown hysteria:hysteria /etc/hysteria/server.crt /etc/hysteria/server.key && '
        f'chmod 644 /etc/hysteria/server.crt && chmod 600 /etc/hysteria/server.key',
        silent=True,
    )
    return '/etc/hysteria/server.crt', '/etc/hysteria/server.key'


def deploy_hysteria2(client, hy2_domain='', hy2_email=None, self_signed=False, hy2_ports='20000-50000'):
    """部署/更新 Hysteria 2 服务端，返回字典含 password/domain/cert/key 等"""
    print('\n' + '=' * 55)
    print('  [3/5] 部署 Hysteria 2 (UDP 443 + 端口跳跃)')
    print('=' * 55)

    # 1. 创建系统用户
    run(client, 'id -u hysteria >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin hysteria', silent=True)

    # 2. 下载官方二进制（自动适配 amd64 / arm64）
    arch_raw = run(client, 'uname -m', silent=True)
    bin_arch = 'arm64' if 'aarch64' in arch_raw or 'arm64' in arch_raw else 'amd64'
    if run(client, 'test -x /usr/local/bin/hysteria && echo OK', silent=True) != 'OK':
        print(f'  下载 Hysteria 2 ({bin_arch})...')
        url = f'https://github.com/apernet/hysteria/releases/latest/download/hysteria-linux-{bin_arch}'
        run(client, f'curl -4 -fsSL -o /usr/local/bin/hysteria {shlex.quote(url)} && chmod 755 /usr/local/bin/hysteria', timeout=180, check=True)
    ver = run(client, '/usr/local/bin/hysteria version 2>/dev/null | head -n 1', silent=True)
    print(f'  二进制版本: {ver or "已安装"}')

    # 3. 准备证书
    tls_cert = tls_key = ''
    if hy2_domain:
        tls_cert, tls_key = issue_acme_cert(client, hy2_domain, email=hy2_email)
        if not tls_cert:
            return None
        sni = hy2_domain
        skip_verify = False
    elif self_signed:
        issue_self_signed_cert(client, sni='bing.com')
        sni = 'bing.com'
        skip_verify = True
    else:
        return None

    # 4. 生成或复用强随机密码（保存在 /etc/hysteria/.auth_pass，chmod 600）
    existing_pass = run(client, 'cat /etc/hysteria/.auth_pass 2>/dev/null', silent=True).strip()
    if existing_pass:
        hy2_password = existing_pass
        print('  ✅ 复用已有 Hysteria2 认证密码')
    else:
        hy2_password = run(client, 'openssl rand -hex 16', silent=True).strip()
        upload_text(client, '/etc/hysteria/.auth_pass', hy2_password + '\n', mode='600')
        print('  ✅ 已生成 32 位随机 Hysteria2 密码')

    # 5. 写入 /etc/hysteria/config.yaml 与 systemd
    hy2_config = f"""\
listen: :443

tls:
  cert: /etc/hysteria/server.crt
  key: /etc/hysteria/server.key

auth:
  type: password
  password: "{hy2_password}"

masquerade:
  type: proxy
  proxy:
    url: https://aws.amazon.com/
    rewriteHost: true

bandwidth:
  up: 300 mbps
  down: 100 mbps

ignoreClientBandwidth: false

quic:
  initStreamReceiveWindow: 8388608
  maxStreamReceiveWindow: 8388608
  initConnReceiveWindow: 20971520
  maxConnReceiveWindow: 20971520
  maxIdleTimeout: 30s
  maxIncomingStreams: 1024
  disablePathMTUDiscovery: false
"""
    upload_text(client, '/etc/hysteria/config.yaml', hy2_config, mode='640')
    run(client, 'chown -R hysteria:hysteria /etc/hysteria/config.yaml /etc/hysteria/server.crt /etc/hysteria/server.key', silent=True)

    hy2_service = """\
[Unit]
Description=Hysteria 2 Server Service
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=hysteria
Group=hysteria
ExecStart=/usr/local/bin/hysteria server -c /etc/hysteria/config.yaml
Restart=on-failure
RestartSec=3
LimitNOFILE=1048576
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE

[Install]
WantedBy=multi-user.target
"""
    upload_text(client, '/etc/systemd/system/hysteria-server.service', hy2_service, mode='644')

    # 6. 放行 UDP 443 + 端口跳跃范围
    open_firewall_port(client, '443', 'udp')
    if hy2_ports:
        open_firewall_port(client, hy2_ports.replace('-', ':'), 'udp')

    run(client, 'systemctl daemon-reload && systemctl enable hysteria-server && systemctl restart hysteria-server', silent=True)
    time.sleep(2)

    if run(client, 'systemctl is-active hysteria-server 2>/dev/null', silent=True) == 'active':
        print(f'  ✅ Hysteria 2 启动成功 (UDP 443, 跳跃端口: {hy2_ports or "未启用"})')
        return {
            'domain': hy2_domain,
            'port': '443',
            'ports': hy2_ports,
            'password': hy2_password,
            'sni': sni,
            'skip_cert_verify': 'true' if skip_verify else 'false',
            'tls_cert': tls_cert,
            'tls_key': tls_key,
        }

    print('  ❌ Hysteria 2 启动失败，查看最近日志：')
    run(client, 'journalctl -u hysteria-server -n 20 --no-pager', desc='hysteria-server 日志')
    return None


# ────────────────────────────────────────────────
# 步骤 4：日本家宽裸机网关部署（vpngate-gw + VLESS+WS+TLS 加密入口 + 自动保鲜）
# ────────────────────────────────────────────────

MIHOMO_VERSION = 'v1.19.35'
MIHOMO_RELEASES = {
    'x86_64': (
        f'https://github.com/MetaCubeX/mihomo/releases/download/{MIHOMO_VERSION}/mihomo-linux-amd64-compatible-{MIHOMO_VERSION}.gz',
        '798912cbd19709af3851cfa774870c60750f6475d78dbf3379b56c68cd81ed6f',
    ),
    'aarch64': (
        f'https://github.com/MetaCubeX/mihomo/releases/download/{MIHOMO_VERSION}/mihomo-linux-arm64-{MIHOMO_VERSION}.gz',
        'c905e5b269be631c0b0335ea23e26693d168f01ffc6bedcd818f6e7fa86fcf94',
    ),
}

JP_WATCHDOG_PY = '''#!/usr/bin/env python3
"""Lightweight 1-minute watchdog for vpngate-gw.
Prevents url-test/fallback from sticking to a dead node between 30m harvests.
"""
import json
import os
import subprocess
import time
from urllib.parse import quote
from urllib.request import Request, urlopen

DIR = '/opt/vpngate-gw'
API = 'http://127.0.0.1:9090'
STATE_FILE = os.path.join(DIR, '.watchdog_state.json')
SECRET_FILE = os.path.join(DIR, 'controller-secret.txt')
HARVEST_CMD = [
    '/usr/bin/flock', '-n', '/run/vpngate-harvest.lock',
    '/usr/bin/python3', '/opt/vpngate-gw/harvest.py',
    '--dir', '/opt/vpngate-gw',
    '--mihomo', '/opt/vpngate-gw/mihomo',
    '--service', 'vpngate-gw',
    '--public-host', '127.0.0.1',
    '--country', 'JP',
    '--ss-port', '18443',
    '--pin-port', '18444',
    '--risk-scoring',
    '--concurrency', '2',
    '--pool-verify-budget', '240',
]


def load_state():
    try:
        return json.load(open(STATE_FILE, 'r', encoding='utf-8'))
    except Exception:
        return {'health_fails': 0, 'pinned_dead': 0, 'last_early': 0}


def save_state(st):
    with open(STATE_FILE, 'w', encoding='utf-8') as f:
        json.dump(st, f)


def probe():
    try:
        r = subprocess.run(
            ['curl', '-s', '-o', '/dev/null', '--max-time', '8',
             '-x', 'http://127.0.0.1:7890', '-w', '%{http_code}',
             'https://www.google.com/generate_204'],
            capture_output=True, text=True, timeout=12
        )
        return r.stdout.strip() == '204'
    except Exception:
        return False


def api_headers():
    try:
        return {'Authorization': 'Bearer ' + open(SECRET_FILE, 'r', encoding='utf-8').read().strip()}
    except Exception:
        return {}


def check_and_unstick(force_retest):
    hdrs = api_headers()
    try:
        with urlopen(Request(API + '/proxies', headers=hdrs), timeout=5) as resp:
            proxies = json.load(resp).get('proxies', {})
    except Exception:
        return False, False

    switched = False
    if force_retest:
        for name in proxies:
            if name.startswith('优选') or name.startswith('自动切换'):
                try:
                    url = (API + '/group/' + quote(name, safe='') +
                           '/delay?url=https%3A%2F%2F1.1.1.1%2Fcdn-cgi%2Ftrace&timeout=5000')
                    with urlopen(Request(url, headers=hdrs), timeout=8) as r:
                        if 200 <= r.status < 300:
                            switched = True
                except Exception:
                    pass

    pinned_dead = any(
        isinstance(g, dict)
        and gname.startswith('钉死')
        and bool(g.get('now'))
        and isinstance(proxies.get(g.get('now')), dict)
        and proxies[g.get('now')].get('alive') is False
        for gname, g in proxies.items()
    )
    return switched, pinned_dead


def main():
    st = load_state()
    ok = probe()
    if ok:
        _, pinned_dead = check_and_unstick(False)
    else:
        switched, pinned_dead = check_and_unstick(True)
        if switched and probe():
            ok = True

    st['health_fails'] = 0 if ok else st.get('health_fails', 0) + 1
    st['pinned_dead'] = st.get('pinned_dead', 0) + 1 if pinned_dead else 0

    now = int(time.time())
    if (st['health_fails'] >= 2 or st['pinned_dead'] >= 2) and (now - st.get('last_early', 0) >= 600):
        st['last_early'] = now
        st['health_fails'] = 0
        st['pinned_dead'] = 0
        save_state(st)
        with open(os.path.join(DIR, 'harvest.err'), 'a', encoding='utf-8') as errf:
            subprocess.Popen(HARVEST_CMD, stdout=subprocess.DEVNULL, stderr=errf)
        return

    save_state(st)


if __name__ == '__main__':
    main()
'''


def deploy_jp_home_gateway(client, sftp, hy2_info=None, edge_port=2083):
    """部署日本家宽裸机网关（vpngate-gw 仅监听 127.0.0.1 + vpngate-edge VLESS+WS+TLS 1.3 加密入口 + 自动保鲜）"""
    print('\n' + '=' * 55)
    print('  [4/6] 部署日本家宽网关（自动池 + 钉死入口 + 自动保鲜）')
    print('=' * 55)

    arch = run(client, 'uname -m', silent=True).strip()
    if arch not in MIHOMO_RELEASES:
        print(f'  ❌ 不支持的 CPU 架构: {arch}（仅支持 x86_64 / aarch64）')
        return False

    tun_ok = run(client, 'test -c /dev/net/tun && echo OK', silent=True)
    if tun_ok != 'OK':
        print('  ❌ 缺少 /dev/net/tun 设备，无法进行真 OpenVPN 隧道测活')
        return False

    print('  1) 安装依赖 (openvpn / curl / flock) 并校验 Mihomo 二进制...')
    run(
        client,
        'export DEBIAN_FRONTEND=noninteractive && '
        '(command -v apt-get >/dev/null 2>&1 && apt-get update -qq && apt-get install -y -qq openvpn curl util-linux || '
        'yum install -y -q openvpn curl util-linux)',
        timeout=180,
        silent=True,
    )
    run(client, 'mkdir -p /opt/vpngate-gw/edge && chmod 700 /opt/vpngate-gw', silent=True)

    cur_ver = run(client, '/opt/vpngate-gw/mihomo -v 2>/dev/null || true', silent=True)
    if MIHOMO_VERSION not in cur_ver:
        url, expected_sha = MIHOMO_RELEASES[arch]
        dl_res = run(
            client,
            f'curl -fsSL {shlex.quote(url)} -o /tmp/mihomo.gz && '
            f'echo "{expected_sha}  /tmp/mihomo.gz" | sha256sum -c - && '
            f'gunzip -f /tmp/mihomo.gz && mv /tmp/mihomo /opt/vpngate-gw/mihomo && '
            f'chmod 755 /opt/vpngate-gw/mihomo && /opt/vpngate-gw/mihomo -v',
            timeout=120,
            silent=True,
        )
        if MIHOMO_VERSION not in dl_res:
            print(f'  ❌ Mihomo 下载或 SHA-256 校验失败: {dl_res}')
            return False
    print(f'  ✅ Mihomo {MIHOMO_VERSION} ({arch}) SHA-256 校验就绪')

    print('  2) 拉取 vpngate-auto-sub 收割脚本并强制绑定 127.0.0.1（零公网裸 SS 暴露）...')
    patch_cmd = r'''
set -euo pipefail
curl -fsSL "https://raw.githubusercontent.com/erick-hj010/vpngate-auto-sub/main/scripts/build_clash.py" -o /opt/vpngate-gw/build_clash.py
curl -fsSL "https://raw.githubusercontent.com/erick-hj010/vpngate-auto-sub/main/scripts/harvest.py" -o /opt/vpngate-gw/harvest.py
chmod 700 /opt/vpngate-gw/build_clash.py /opt/vpngate-gw/harvest.py
python3 - <<'PY'
p = '/opt/vpngate-gw/harvest.py'
s = open(p, 'r', encoding='utf-8').read()
pairs = [
    ('"    type: shadowsocks",\n                 "    port: %d" % SS_PORT,',
     '"    type: shadowsocks",\n                 "    listen: 127.0.0.1",\n                 "    port: %d" % SS_PORT,'),
    ('"    type: shadowsocks",\n                      "    port: %d" % PIN_PORTS[country],',
     '"    type: shadowsocks",\n                      "    listen: 127.0.0.1",\n                      "    port: %d" % PIN_PORTS[country],'),
    ('"    type: shadowsocks",\n                      "    port: %d" % UR_PORT,',
     '"    type: shadowsocks",\n                      "    listen: 127.0.0.1",\n                      "    port: %d" % UR_PORT,'),
]
for old, new in pairs:
    assert old in s, f"missing patch marker: {old}"
    s = s.replace(old, new, 1)
open(p, 'w', encoding='utf-8').write(s)
print("PATCH_OK")
PY
'''
    if 'PATCH_OK' not in run(client, patch_cmd, timeout=60, silent=True):
        print('  ❌ 拉取或修补 harvest.py 失败')
        return False

    gw_unit = """\
[Unit]
Description=VPNGate JP Residential Gateway (Mihomo)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/vpngate-gw
ExecStart=/opt/vpngate-gw/mihomo -d /opt/vpngate-gw -f /opt/vpngate-gw/config.yaml
Restart=always
RestartSec=3
MemoryMax=280M
CPUQuota=60%
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
"""
    upload_text(client, '/etc/systemd/system/vpngate-gw.service', gw_unit, mode='644')
    run(client, 'systemctl daemon-reload && systemctl enable vpngate-gw', silent=True)

    print('  3) 执行首轮日本家宽真 OpenVPN 实测收割 + 风险评分选钉（约 2-4 分钟，请稍候）...')
    harv_out = run(
        client,
        'cd /opt/vpngate-gw && python3 /opt/vpngate-gw/harvest.py '
        '--dir /opt/vpngate-gw --mihomo /opt/vpngate-gw/mihomo --service vpngate-gw '
        '--public-host 127.0.0.1 --country JP --ss-port 18443 --pin-port 18444 '
        '--risk-scoring --concurrency 2 --pool-verify-budget 240',
        timeout=420,
        silent=True,
    )
    gw_active = run(client, 'systemctl is-active vpngate-gw 2>/dev/null', silent=True)
    if gw_active != 'active':
        print('  ❌ vpngate-gw 首轮收割或启动失败')
        print(harv_out[-1000:])
        return False
    for line in harv_out.splitlines():
        if 'harvest done[JP]' in line or 'PINNED SWITCH' in line:
            print(f'  {line}')

    # 确定 TLS 证书与接入域名/IP（优先复用已有真证书，无域名时复用 HY2 自签证书）
    existing_cfg = parse_kv_config(run(client, f'cat {REMOTE_DIR}/config.conf 2>/dev/null', silent=True))
    cert_file = (hy2_info.get('tls_cert') if hy2_info else '') or existing_cfg.get('TLS_CERT', '')
    key_file = (hy2_info.get('tls_key') if hy2_info else '') or existing_cfg.get('TLS_KEY', '')
    domain = (hy2_info.get('domain') if hy2_info else '') or existing_cfg.get('HY2_DOMAIN', '')
    skip_verify = False

    if not (cert_file and key_file and run(client, f'test -f {shlex.quote(cert_file)} && echo OK', silent=True) == 'OK'):
        if run(client, 'test -f /etc/hysteria/server.crt && test -f /etc/hysteria/server.key && echo OK', silent=True) == 'OK':
            cert_file, key_file = '/etc/hysteria/server.crt', '/etc/hysteria/server.key'
            skip_verify = True
        else:
            cert_file, key_file = issue_self_signed_cert(client)
            skip_verify = True

    if not domain:
        domain = (
            existing_cfg.get('SERVER_IP')
            or run(client, 'curl -4 -s --max-time 10 ifconfig.me 2>/dev/null || curl -4 -s --max-time 10 ip.sb 2>/dev/null', silent=True).strip()
        )
        skip_verify = True

    cert_dir = os.path.dirname(cert_file)

    print(f'  4) 部署前端加密入口 vpngate-edge (VLESS+WS+TLS 1.3 :{edge_port}, 证书: {cert_file})...')
    gen_edge_py = (
        "import json, os, secrets, sys, uuid\n"
        "domain, edge_port, cert_file, key_file, skip_v = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5] == '1'\n"
        "sec_path = '/opt/vpngate-gw/edge/secrets.json'\n"
        "if os.path.exists(sec_path):\n"
        "    sec = json.load(open(sec_path, 'r', encoding='utf-8'))\n"
        "else:\n"
        "    sec = {'uuid_auto': str(uuid.uuid4()), 'uuid_pin_jp': str(uuid.uuid4()), 'ws_path': '/jp-' + secrets.token_hex(6)}\n"
        "sec['domain'] = domain\n"
        "sec['edge_port'] = edge_port\n"
        "sec['skip_cert_verify'] = skip_v\n"
        "fd = os.open(sec_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)\n"
        "with os.fdopen(fd, 'w', encoding='utf-8') as f:\n"
        "    json.dump(sec, f, indent=2)\n"
        "ss_auto = open('/opt/vpngate-gw/sspass.txt', 'r', encoding='utf-8').read().strip()\n"
        "ss_pin = open('/opt/vpngate-gw/sspass-pinned.txt', 'r', encoding='utf-8').read().strip()\n"
        "cfg = (\n"
        "    'mode: rule\\nlog-level: warning\\nipv6: false\\n\\n'\n"
        "    'listeners:\\n'\n"
        "    '  - name: vless-ws-tls\\n    type: vless\\n    listen: 0.0.0.0\\n'\n"
        "    f'    port: {edge_port}\\n'\n"
        "    f'    ws-path: \"{sec[\"ws_path\"]}\"\\n'\n"
        "    f'    certificate: \"{cert_file}\"\\n'\n"
        "    f'    private-key: \"{key_file}\"\\n'\n"
        "    '    users:\\n'\n"
        "    f'      - username: auto\\n        uuid: \"{sec[\"uuid_auto\"]}\"\\n'\n"
        "    f'      - username: pin-jp\\n        uuid: \"{sec[\"uuid_pin_jp\"]}\"\\n\\n'\n"
        "    'proxies:\\n'\n"
        "    '  - name: gw-auto\\n    type: ss\\n    server: 127.0.0.1\\n    port: 18443\\n'\n"
        "    f'    cipher: chacha20-ietf-poly1305\\n    password: \"{ss_auto}\"\\n    udp: false\\n'\n"
        "    '  - name: gw-pin-jp\\n    type: ss\\n    server: 127.0.0.1\\n    port: 18444\\n'\n"
        "    f'    cipher: chacha20-ietf-poly1305\\n    password: \"{ss_pin}\"\\n    udp: false\\n\\n'\n"
        "    'rules:\\n  - IN-USER,auto,gw-auto\\n  - IN-USER,pin-jp,gw-pin-jp\\n  - MATCH,REJECT\\n'\n"
        ")\n"
        "fd2 = os.open('/opt/vpngate-gw/edge/config.yaml', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)\n"
        "with os.fdopen(fd2, 'w', encoding='utf-8') as f:\n"
        "    f.write(cfg)\n"
        "print('EDGE_GEN_OK')\n"
    )
    res_edge = run(
        client,
        f'python3 -c {shlex.quote(gen_edge_py)} '
        f'{shlex.quote(domain)} {edge_port} {shlex.quote(cert_file)} {shlex.quote(key_file)} {"1" if skip_verify else "0"} && '
        f'SAFE_PATHS={shlex.quote(cert_dir)} /opt/vpngate-gw/mihomo -t -d /opt/vpngate-gw/edge -f /opt/vpngate-gw/edge/config.yaml',
        timeout=30,
        silent=True,
    )
    if 'EDGE_GEN_OK' not in res_edge or 'test is successful' not in res_edge:
        print(f'  ❌ vpngate-edge 配置生成或校验失败: {res_edge}')
        return False

    edge_unit = f"""\
[Unit]
Description=VPNGate VLESS+WS+TLS Edge Entrance (Mihomo)
After=network-online.target vpngate-gw.service
Wants=network-online.target vpngate-gw.service

[Service]
Type=simple
WorkingDirectory=/opt/vpngate-gw/edge
Environment=SAFE_PATHS={cert_dir}
ExecStart=/opt/vpngate-gw/mihomo -d /opt/vpngate-gw/edge -f /opt/vpngate-gw/edge/config.yaml
Restart=always
RestartSec=3
MemoryMax=80M
CPUQuota=30%
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
"""
    upload_text(client, '/etc/systemd/system/vpngate-edge.service', edge_unit, mode='644')

    print('  5) 安装 30 分钟收割保鲜 cron、1 分钟 watchdog 与每日证书指纹重载...')
    with sftp.open('/opt/vpngate-gw/watchdog.py', 'w') as f:
        f.write(JP_WATCHDOG_PY)
    run(client, 'chmod 700 /opt/vpngate-gw/watchdog.py', silent=True)

    cert_watch_sh = f"""\
#!/bin/sh
set -eu
CERT={shlex.quote(cert_file)}
STAMP=/opt/vpngate-gw/.cert.sha256
CUR=$(sha256sum "$CERT" | awk '{{print $1}}')
OLD=$(cat "$STAMP" 2>/dev/null || true)
if [ "$CUR" != "$OLD" ]; then
  printf '%s\\n' "$CUR" > "$STAMP"
  if [ -n "$OLD" ]; then
    systemctl restart vpngate-edge
  fi
fi
"""
    upload_text(client, '/opt/vpngate-gw/cert_watch.sh', cert_watch_sh, mode='700')
    run(client, '/opt/vpngate-gw/cert_watch.sh', silent=True)

    cron_text = (
        "SHELL=/bin/sh\n"
        "PATH=/usr/local/sbin:/usr/local/bin:/sbin:/bin:/usr/sbin:/usr/bin\n"
        "*/30 * * * * root flock -n /run/vpngate-harvest.lock /usr/bin/python3 /opt/vpngate-gw/harvest.py "
        "--dir /opt/vpngate-gw --mihomo /opt/vpngate-gw/mihomo --service vpngate-gw --public-host 127.0.0.1 "
        "--country JP --ss-port 18443 --pin-port 18444 --risk-scoring --concurrency 2 --pool-verify-budget 240 "
        "2>> /opt/vpngate-gw/harvest.err\n"
        "15 4 * * * root /opt/vpngate-gw/cert_watch.sh 2>> /opt/vpngate-gw/cert-watch.err\n"
    )
    upload_text(client, '/etc/cron.d/vpngate-harvest', cron_text, mode='644')

    wd_svc = """\
[Unit]
Description=VPNGate Gateway Watchdog Probe
After=vpngate-gw.service

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /opt/vpngate-gw/watchdog.py
MemoryMax=48M
CPUQuota=20%
"""
    wd_timer = """\
[Unit]
Description=Run VPNGate Gateway Watchdog every minute

[Timer]
OnBootSec=90s
OnUnitActiveSec=60s
AccuracySec=10s

[Install]
WantedBy=timers.target
"""
    upload_text(client, '/etc/systemd/system/vpngate-watchdog.service', wd_svc, mode='644')
    upload_text(client, '/etc/systemd/system/vpngate-watchdog.timer', wd_timer, mode='644')

    open_firewall_port(client, str(edge_port), 'tcp')
    run(client, 'systemctl daemon-reload && systemctl enable --now vpngate-edge vpngate-watchdog.timer && systemctl restart vpngate-edge', silent=True)
    time.sleep(2)

    edge_active = run(client, 'systemctl is-active vpngate-edge 2>/dev/null', silent=True)
    wd_active = run(client, 'systemctl is-active vpngate-watchdog.timer 2>/dev/null', silent=True)
    if edge_active == 'active' and wd_active == 'active':
        print(f'  ✅ 日本家宽网关全栈就绪: vpngate-gw (127.0.0.1) + vpngate-edge (:{edge_port} TLS) + watchdog')
        return True
    print(f'  ❌ vpngate-edge={edge_active}, watchdog={wd_active}')
    run(client, 'journalctl -u vpngate-edge -n 15 --no-pager', desc='vpngate-edge 日志')
    return False


# ────────────────────────────────────────────────
# 步骤 5：订阅服务部署（HTTP + HTTPS TLS 1.3 四节点统一订阅）
# ────────────────────────────────────────────────

def configure_xui_sub_uri(client, db_path, sub_uri):
    """配置 3x-ui 官方订阅设置：仅监听本机 127.0.0.1:2097（不对外暴露、释放 2096），
    并将 subURI 指向 sub-server，使 3x-ui 面板二维码直接展示双节点加密订阅链接"""
    py_code = (
        "import sqlite3, sys\n"
        "db_path, sub_uri = sys.argv[1], sys.argv[2]\n"
        "desired = {\n"
        "    'subEnable': 'true',\n"
        "    'subListen': '127.0.0.1',\n"
        "    'subPort': '2097',\n"
        "    'subURI': sub_uri,\n"
        "}\n"
        "conn = sqlite3.connect(db_path)\n"
        "c = conn.cursor()\n"
        "changed = False\n"
        "for k, v in desired.items():\n"
        "    c.execute('SELECT id, value FROM settings WHERE key=? ORDER BY id', (k,))\n"
        "    rows = c.fetchall()\n"
        "    if len(rows) == 1 and str(rows[0][1]) == v:\n"
        "        continue\n"
        "    changed = True\n"
        "    if rows:\n"
        "        keep_id = rows[0][0]\n"
        "        c.execute('UPDATE settings SET value=? WHERE id=?', (v, keep_id))\n"
        "        c.execute('DELETE FROM settings WHERE key=? AND id!=?', (k, keep_id))\n"
        "    else:\n"
        "        c.execute('INSERT INTO settings (key, value) VALUES (?, ?)', (k, v))\n"
        "if changed:\n"
        "    conn.commit()\n"
        "    print('UPDATED')\n"
        "else:\n"
        "    print('UNCHANGED')\n"
        "conn.close()\n"
    )
    res = run(
        client,
        f'python3 -c {shlex.quote(py_code)} {shlex.quote(db_path)} {shlex.quote(sub_uri)}',
        silent=True,
    )
    if res == 'UPDATED':
        print(f'  同步 3x-ui 面板订阅二维码地址 -> {sub_uri}（收拢 3x-ui 原生订阅至 127.0.0.1:2097）...')
        run(client, 'systemctl restart x-ui', timeout=30, silent=True)
        time.sleep(2)
        print('  ✅ 3x-ui 已同步 subURI 并释放 :2096，VLESS-Reality 入站保持运行')
    else:
        print(f'  ✅ 3x-ui 面板 subURI 已对齐 ({sub_uri})，无需重启 x-ui')


def make_systemd_service():
    return b"""\
[Unit]
Description=Clash Subscription Service (HTTP + HTTPS TLS 1.3)
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/sub-server
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 /opt/sub-server/sub_server.py
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
"""


def make_server_config(server_ip, sub_port, db_path='/etc/x-ui/x-ui.db', existing=None, hy2_info=None, tls_port=0):
    """生成服务器端 config.conf，保留已有自定义字段并写入 HY2 / TLS 参数"""
    existing = existing or {}
    merged = {
        'SERVER_IP': server_ip,
        'SUB_PORT': sub_port,
        'DB_PATH': db_path,
        'PROFILE_NAME': existing.get('PROFILE_NAME', 'Buddy'),
        'LOG_FILE': existing.get('LOG_FILE', '/opt/sub-server/sub.log'),
        'REQUEST_TIMEOUT': existing.get('REQUEST_TIMEOUT', '10'),
        'RATE_LIMIT': existing.get('RATE_LIMIT', '10'),
        'RATE_WINDOW': existing.get('RATE_WINDOW', '60'),
        'TRUSTED_PROXIES': existing.get('TRUSTED_PROXIES', '127.0.0.1,::1'),
        'HY2_DOMAIN': existing.get('HY2_DOMAIN', ''),
        'HY2_PORT': existing.get('HY2_PORT', '443'),
        'HY2_PORTS': existing.get('HY2_PORTS', '20000-50000'),
        'HY2_PASSWORD': existing.get('HY2_PASSWORD', ''),
        'HY2_UP_MBPS': existing.get('HY2_UP_MBPS', '50'),
        'HY2_DOWN_MBPS': existing.get('HY2_DOWN_MBPS', '200'),
        'HY2_SKIP_CERT_VERIFY': existing.get('HY2_SKIP_CERT_VERIFY', 'false'),
        'HY2_SNI': existing.get('HY2_SNI', ''),
        'TLS_PORT': existing.get('TLS_PORT', ''),
        'TLS_CERT': existing.get('TLS_CERT', ''),
        'TLS_KEY': existing.get('TLS_KEY', ''),
    }
    if hy2_info:
        merged['HY2_DOMAIN'] = hy2_info['domain']
        merged['HY2_PORT'] = hy2_info['port']
        merged['HY2_PORTS'] = hy2_info['ports']
        merged['HY2_PASSWORD'] = hy2_info['password']
        merged['HY2_SNI'] = hy2_info['sni']
        merged['HY2_SKIP_CERT_VERIFY'] = hy2_info['skip_cert_verify']
        if tls_port and hy2_info.get('tls_cert') and hy2_info.get('tls_key'):
            merged['TLS_PORT'] = str(tls_port)
            merged['TLS_CERT'] = hy2_info['tls_cert']
            merged['TLS_KEY'] = hy2_info['tls_key']

    if tls_port and (merged['TLS_CERT'] and merged['TLS_KEY']):
        merged['TLS_PORT'] = str(tls_port)
    elif tls_port == -1:
        merged['TLS_PORT'] = ''

    return ''.join(f'{k}={v}\n' for k, v in merged.items()).encode('utf-8')


def deploy_sub_service(
    client,
    sftp,
    db_path,
    force_new_port=False,
    force_new_tls_port=False,
    hy2_info=None,
    tls_port=0,
    keep_xui_sub=False,
):
    """部署/更新四节点统一订阅服务，返回 (server_ip, sub_port, active_tls_port, hy2_domain)"""
    print('\n' + '=' * 55)
    print('  [5/6] 部署/更新 Clash 四节点统一订阅服务')
    print('=' * 55)

    existing_raw = run(client, f'cat {REMOTE_DIR}/config.conf 2>/dev/null', silent=True)
    existing_cfg = parse_kv_config(existing_raw)

    server_ip = run(
        client,
        'curl -4 -s --max-time 10 ifconfig.me 2>/dev/null || curl -4 -s --max-time 10 ip.sb 2>/dev/null',
        silent=True,
    ).strip() or existing_cfg.get('SERVER_IP', '')

    if not server_ip:
        print('  ❌ 无法获取公网 IP')
        return None, None, 0, ''

    if not force_new_port and existing_cfg.get('SUB_PORT', '').isdigit():
        sub_port = existing_cfg['SUB_PORT']
        print(f'  HTTP  订阅端口: {sub_port} (复用已有端口，原订阅链接 0 影响)')
    else:
        sub_port = pick_available_port(client)
        print(f'  HTTP  订阅端口: {sub_port} (5 位随机生成)')

    has_tls_cert = bool(
        (hy2_info and hy2_info.get('tls_cert') and hy2_info.get('tls_key'))
        or (existing_cfg.get('TLS_CERT') and existing_cfg.get('TLS_KEY'))
    )
    if tls_port < 0 or not has_tls_cert:
        active_tls_port = 0
    elif tls_port > 0:
        active_tls_port = tls_port
        print(f'  HTTPS 订阅端口: {active_tls_port} (用户指定)')
    elif not (force_new_port or force_new_tls_port) and existing_cfg.get('TLS_PORT', '').isdigit() and int(existing_cfg['TLS_PORT']) >= 10000:
        active_tls_port = int(existing_cfg['TLS_PORT'])
        print(f'  HTTPS 订阅端口: {active_tls_port} (复用已有 5 位端口)')
    else:
        active_tls_port = int(pick_available_port(client, exclude=[sub_port]))
        print(f'  HTTPS 订阅端口: {active_tls_port} (5 位随机生成，防公网高频端口扫描)')

    hy2_domain = (hy2_info['domain'] if hy2_info else existing_cfg.get('HY2_DOMAIN', ''))

    # 自动把 3x-ui 面板的 subURI 对齐到本服务地址，并将 3x-ui 原生监听收拢至 127.0.0.1:2097（零公网暴露 + 面板可直接扫订阅二维码）
    if not keep_xui_sub:
        if active_tls_port and hy2_domain:
            panel_sub_uri = f'https://{hy2_domain}:{active_tls_port}/sub/'
        else:
            panel_sub_uri = f'http://{server_ip}:{sub_port}/sub/'
        configure_xui_sub_uri(client, db_path, panel_sub_uri)

    run(client, f'mkdir -p {REMOTE_DIR}', silent=True)

    local_script = os.path.join(SCRIPT_DIR, 'sub_server.py')
    if not os.path.exists(local_script):
        print(f'  ❌ 脚本文件不存在: {local_script}')
        return None, None, 0, ''

    with open(local_script, 'rb') as f:
        script_content = f.read()
    with sftp.open(f'{REMOTE_DIR}/sub_server.py', 'wb') as f:
        f.write(script_content)
    run(client, f'chmod 755 {REMOTE_DIR}/sub_server.py', silent=True)

    cfg_bytes = make_server_config(
        server_ip, sub_port, db_path, existing=existing_cfg, hy2_info=hy2_info, tls_port=active_tls_port
    )
    with sftp.open(f'{REMOTE_DIR}/config.conf', 'wb') as f:
        f.write(cfg_bytes)
    run(client, f'chmod 600 {REMOTE_DIR}/config.conf', silent=True)

    with sftp.open(SERVICE_FILE, 'wb') as f:
        f.write(make_systemd_service())
    run(client, 'systemctl daemon-reload && systemctl enable sub-server', silent=True)

    open_firewall_port(client, sub_port, 'tcp')
    if active_tls_port:
        open_firewall_port(client, str(active_tls_port), 'tcp')

    run(client, 'systemctl restart sub-server', silent=True)
    time.sleep(2)

    status = run(client, 'systemctl is-active sub-server 2>/dev/null', silent=True)
    if status == 'active':
        ping_http = run(client, f'curl -s --max-time 5 http://127.0.0.1:{sub_port}/ping', silent=True)
        print(f'  ✅ HTTP  订阅健康检查 (:{sub_port}): {ping_http}')
        if active_tls_port:
            ping_https = run(client, f'curl -sk --tlsv1.3 --max-time 5 https://127.0.0.1:{active_tls_port}/ping', silent=True)
            print(f'  ✅ HTTPS 订阅健康检查 (:{active_tls_port}, TLS 1.3): {ping_https}')
    else:
        print('  ❌ sub-server 启动失败')
        run(client, 'journalctl -u sub-server -n 20 --no-pager', desc='错误日志')

    return server_ip, sub_port, active_tls_port, hy2_domain


# ────────────────────────────────────────────────
# 步骤 5：部署报告
# ────────────────────────────────────────────────

def get_xui_panel_info(client, db_path):
    py_code = (
        "import sqlite3, sys\n"
        "try:\n"
        "    conn = sqlite3.connect(sys.argv[1])\n"
        "    c = conn.cursor()\n"
        "    c.execute(\"SELECT key, value FROM settings WHERE key IN ('webPort', 'webBasePath')\")\n"
        "    data = dict(c.fetchall())\n"
        "    print(data.get('webPort', '2053'))\n"
        "    print(data.get('webBasePath', '/'))\n"
        "    conn.close()\n"
        "except Exception:\n"
        "    print('2053')\n"
        "    print('/')\n"
    )
    out = run(client, f'python3 -c {shlex.quote(py_code)} {shlex.quote(db_path)} 2>/dev/null', silent=True)
    lines = out.splitlines()
    port = lines[0].strip() if len(lines) >= 1 and lines[0].strip() else '2053'
    base_path = lines[1].strip() if len(lines) >= 2 and lines[1].strip() else '/'
    if not base_path.startswith('/'):
        base_path = '/' + base_path
    return port, base_path


def get_users(client, db_path):
    py_code = (
        "import sqlite3, json, sys\n"
        "try:\n"
        "    conn = sqlite3.connect(sys.argv[1])\n"
        "    c = conn.cursor()\n"
        "    c.execute('SELECT settings FROM inbounds WHERE enable=1')\n"
        "    for row in c.fetchall():\n"
        "        for cl in json.loads(row[0] or '{}').get('clients', []):\n"
        "            if cl.get('enable', True) is False:\n"
        "                continue\n"
        "            sub_id = cl.get('subId', '')\n"
        "            email = cl.get('email', 'N/A')\n"
        "            if sub_id:\n"
        "                print(f'{email}|{sub_id}')\n"
        "    conn.close()\n"
        "except Exception:\n"
        "    pass\n"
    )
    users = run(client, f'python3 -c {shlex.quote(py_code)} {shlex.quote(db_path)} 2>/dev/null', silent=True)
    result = []
    for line in users.strip().splitlines():
        if '|' in line:
            email, sub_id = line.split('|', 1)
            result.append((email, sub_id))
    return result


def print_deploy_report(client, server_ip, sub_port, tls_port, hy2_domain, db_path):
    hostname = run(client, 'hostname', silent=True)
    os_info = run(client, 'grep "^PRETTY_NAME=" /etc/os-release 2>/dev/null | cut -d= -f2- | tr -d \'"\'', silent=True)
    kernel = run(client, 'uname -r', silent=True)

    xui_status = (run(client, 'systemctl is-active x-ui 2>/dev/null', silent=True) or 'inactive').splitlines()[0]
    hy2_status = (run(client, 'systemctl is-active hysteria-server 2>/dev/null', silent=True) or 'inactive').splitlines()[0]
    jp_gw_status = (run(client, 'systemctl is-active vpngate-gw 2>/dev/null', silent=True) or 'inactive').splitlines()[0]
    jp_edge_status = (run(client, 'systemctl is-active vpngate-edge 2>/dev/null', silent=True) or 'inactive').splitlines()[0]
    jp_wd_status = (run(client, 'systemctl is-active vpngate-watchdog.timer 2>/dev/null', silent=True) or 'inactive').splitlines()[0]
    jp_pin_ip = run(
        client,
        'python3 -c "import json; d=json.load(open(\'/opt/vpngate-gw/harvest_state.json\')); '
        'print(d.get(\'pinned_by_country\',{}).get(\'JP\',{}).get(\'ip\',\'\'))" 2>/dev/null || true',
        silent=True,
    )
    sub_status = (run(client, 'systemctl is-active sub-server 2>/dev/null', silent=True) or 'inactive').splitlines()[0]
    bbr_status = run(client, 'sysctl -n net.ipv4.tcp_congestion_control 2>/dev/null', silent=True)

    panel_port, panel_path = get_xui_panel_info(client, db_path)
    users = get_users(client, db_path)

    print('\n' + '=' * 55)
    print('  [6/6] ✅ 四节点全栈部署完成! — 部署报告')
    print('=' * 55)

    print('\n📋 服务器信息')
    print(f'  服务器 IP: {server_ip}')
    print(f'  主机名: {hostname}')
    print(f'  操作系统: {os_info or "Unknown"}')
    print(f'  内核版本: {kernel}')

    print('\n🔧 服务状态')
    print(f'  3x-ui:       {"✅" if xui_status == "active" else "❌"} {xui_status} (面板端口: {panel_port})')
    print(f'  Hysteria 2:  {"✅" if hy2_status == "active" else "⚪"} {hy2_status}' + (f' ({hy2_domain}:443 UDP)' if hy2_domain else ''))
    print(f'  日本家宽网关: {"✅" if (jp_gw_status == "active" and jp_edge_status == "active") else "⚪"} gw={jp_gw_status} / edge={jp_edge_status} / wd={jp_wd_status}' + (f' (钉死IP: {jp_pin_ip})' if jp_pin_ip else ''))
    print(f'  BBR:         {"✅" if "bbr" in bbr_status.lower() else "⚠️"} {bbr_status}')
    print(f'  订阅服务:     {"✅" if sub_status == "active" else "❌"} {sub_status} (HTTP:{sub_port}' + (f' / HTTPS:{tls_port})' if tls_port else ')'))

    print('\n📡 订阅地址模板')
    if tls_port and hy2_domain:
        print(f'  HTTPS (推荐): https://{hy2_domain}:{tls_port}/sub/<subId>')
    print(f'  HTTP  (兼容): http://{server_ip}:{sub_port}/sub/<subId>')

    print(f'\n👤 已启用客户端 ({len(users)} 个)')
    if users:
        for email, sub_id in users[:5]:
            print(f'  • {email}: subId={sub_id}')
        if len(users) > 5:
            print(f'  ... 共 {len(users)} 个客户端（完整列表请查看 3x-ui 面板或 status_check.py）')
    else:
        print('  暂无客户端')

    print('\n🌐 管理面板')
    print(f'  3x-ui: http://{server_ip}:{panel_port}{panel_path}')
    print('=' * 55)


def main():
    args = parse_args()

    print('=' * 55)
    print('  🚀 VPS 四节点一键部署与加速工具 (v3)')
    print('  3x-ui + BBR + Hysteria2 + 日本家宽双节点 + 统一订阅')
    print('=' * 55)

    ssh_info = prompt_ssh_info(args)

    # 交互模式下询问 Hysteria 2 证书域名（未传 --only-sub / --only-jp / --skip-hy2 / --hy2-* 时）
    hy2_domain = (args.hy2_domain or '').strip()
    hy2_self_signed = args.hy2_self_signed
    if not (args.only_sub or args.only_jp or args.skip_hy2 or hy2_domain or hy2_self_signed):
        ans = input('\n  请输入二级域名以启用真证书（输入 self 用自签证书 / 直接回车跳过 HY2）: ').strip()
        if ans.lower() == 'self':
            hy2_self_signed = True
        elif ans:
            hy2_domain = ans

    print('\n[连接] SSH 连接服务器...')
    try:
        client = connect_ssh(ssh_info)
    except Exception as e:
        print(f'  ❌ 连接失败: {e}')
        sys.exit(1)

    print('  ✅ 连接成功')
    print(f'  系统类型: {detect_os(client)}')

    sftp = client.open_sftp()
    try:
        db_path = detect_db_path(client)
        backup_vps_state(client, db_path)

        if not args.only_sub and not args.only_hy2 and not args.only_jp:
            if install_3xui(client):
                db_path = detect_db_path(client)
                ensure_default_vless_inbound(client, db_path, sni=args.sni)

        if not args.only_sub and not args.only_jp:
            tune_kernel_and_network(client, hy2_ports=args.hy2_ports if (hy2_domain or hy2_self_signed) else '')

        hy2_info = None
        if not args.only_sub and not args.only_jp and not args.skip_hy2 and (hy2_domain or hy2_self_signed):
            hy2_info = deploy_hysteria2(
                client,
                hy2_domain=hy2_domain,
                hy2_email=args.hy2_email,
                self_signed=hy2_self_signed,
                hy2_ports=args.hy2_ports,
            )

        if not args.only_sub and not args.only_hy2 and not args.skip_jp:
            deploy_jp_home_gateway(
                client,
                sftp,
                hy2_info=hy2_info,
                edge_port=args.jp_edge_port,
            )

        server_ip, sub_port, active_tls_port, final_domain = deploy_sub_service(
            client,
            sftp,
            db_path=db_path,
            force_new_port=args.new_port,
            force_new_tls_port=args.new_tls_port,
            hy2_info=hy2_info,
            tls_port=args.tls_port,
            keep_xui_sub=args.keep_xui_sub,
        )

        if server_ip and sub_port:
            print_deploy_report(client, server_ip, sub_port, active_tls_port, final_domain, db_path)
        else:
            print('\n  ❌ 订阅服务部署失败')
    except Exception as e:
        print(f'\n  ❌ 部署出错: {e}')
        import traceback
        traceback.print_exc()
    finally:
        sftp.close()
        client.close()


if __name__ == '__main__':
    main()
