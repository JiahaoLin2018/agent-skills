#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VPS 四节点全栈服务状态巡检脚本
检查 3x-ui (VLESS-Reality)、BBR/qdisc、Hysteria 2、UDP 端口跳跃、ACME 证书、
日本家宽网关 (vpngate-gw + vpngate-edge + watchdog + 钉死IP/风险分 + 127.0.0.1 隔离)、
HTTP/HTTPS 统一订阅服务、已启用客户端与近期日志
"""

import argparse
import getpass
import os
import shlex
import sys

try:
    import paramiko
except ImportError:
    print('❌ 缺少依赖 paramiko，请先执行: pip3 install paramiko')
    sys.exit(1)

REMOTE_CONFIG = '/opt/sub-server/config.conf'


def parse_args():
    parser = argparse.ArgumentParser(description='检查 VPS 3x-ui / BBR / Hysteria2 / 订阅服务状态')
    parser.add_argument('--host', help='服务器 IP 或域名')
    parser.add_argument('--port', type=int, help='SSH 端口（默认 22）')
    parser.add_argument('--user', help='SSH 用户名（默认 root）')
    parser.add_argument('--key', help='SSH 私钥路径（可选）')
    parser.add_argument('--password-file', help='从文件读取 SSH 密码（可选）')
    return parser.parse_args()


def connect_ssh(args):
    host = args.host or input('服务器 IP: ').strip()
    if not host:
        print('❌ 服务器 IP 不能为空')
        sys.exit(1)

    port = args.port or int(input('SSH 端口 [22]: ').strip() or '22')
    user = args.user or (input('用户名 [root]: ').strip() or 'root')
    key_file = os.path.expanduser(args.key) if args.key else None

    password = ''
    if args.password_file:
        with open(os.path.expanduser(args.password_file), encoding='utf-8') as f:
            password = f.read().strip()
    elif not key_file:
        password = getpass.getpass('密码 [留空则尝试 SSH 密钥]: ').strip()

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    kwargs = {
        'hostname': host,
        'port': port,
        'username': user,
        'timeout': 10,
    }
    if key_file:
        kwargs['key_filename'] = key_file
        kwargs['look_for_keys'] = False
    elif password:
        kwargs['password'] = password
        kwargs['look_for_keys'] = False
    else:
        kwargs['look_for_keys'] = True
        kwargs['allow_agent'] = True

    client.connect(**kwargs)
    return client


def run(client, cmd, timeout=30):
    _, stdout, _ = client.exec_command(cmd, timeout=timeout)
    return stdout.read().decode('utf-8', errors='ignore').strip()


def parse_kv(raw_text):
    cfg = {}
    for line in raw_text.splitlines():
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            k, _, v = line.partition('=')
            cfg[k.strip()] = v.strip()
    return cfg


def main():
    args = parse_args()
    try:
        client = connect_ssh(args)
    except Exception as e:
        print(f'❌ SSH 连接失败: {e}')
        sys.exit(1)

    try:
        cfg = parse_kv(run(client, f'cat {REMOTE_CONFIG} 2>/dev/null'))
        sub_port = cfg.get('SUB_PORT', '3000')
        tls_port = cfg.get('TLS_PORT', '')
        hy2_domain = cfg.get('HY2_DOMAIN', '')
        db_path = cfg.get('DB_PATH', '/etc/x-ui/x-ui.db')
        server_ip = cfg.get('SERVER_IP') or run(
            client, 'curl -4 -s --max-time 5 ifconfig.me 2>/dev/null || curl -4 -s --max-time 5 ip.sb 2>/dev/null'
        )

        print('=' * 55)
        print('  📊 服务状态检查')
        print('=' * 55)

        print('\n📋 系统信息')
        print(f'  主机名: {run(client, "hostname")}')
        print(f'  运行时间: {run(client, "uptime -p 2>/dev/null || uptime")}')
        print(f'  内存: {run(client, "free -h | awk \'/^Mem:/ {print $3\"/\"$2}\'")}')
        print(f'  内核: {run(client, "uname -r")}')

        print('\n🚀 内核与网络调优')
        bbr = run(client, 'sysctl -n net.ipv4.tcp_congestion_control 2>/dev/null')
        qdisc = run(client, 'NIC=$(ip route show default | awk \'/default/{print $5;exit}\'); tc qdisc show dev "$NIC" | head -n 1')
        tune_svc = run(client, 'systemctl is-enabled net-tune-vpn.service 2>/dev/null || echo "none"')
        print(f'  拥塞控制: {"✅" if "bbr" in bbr.lower() else "⚠️"} {bbr}')
        print(f'  队列调度: {qdisc}')
        print(f'  持久化服务: {tune_svc}')

        print('\n🔧 3x-ui (VLESS-Reality)')
        xui = (run(client, 'systemctl is-active x-ui 2>/dev/null') or 'inactive').splitlines()[0]
        print(f'  服务状态: {"✅" if xui == "active" else "❌"} {xui}')

        print('\n⚡ Hysteria 2')
        hy2 = (run(client, 'systemctl is-active hysteria-server 2>/dev/null') or 'inactive').splitlines()[0]
        print(f'  服务状态: {"✅" if hy2 == "active" else "⚪"} {hy2}')
        if hy2_domain:
            print(f'  绑定域名: {hy2_domain}')
            cert_end = run(client, f'openssl x509 -enddate -noout -in /etc/ssl/{shlex.quote(hy2_domain)}/fullchain.pem 2>/dev/null || true')
            if cert_end:
                print(f'  证书到期: {cert_end}')
        nat_hop = run(
            client,
            'nft list table inet hy2_hopping 2>/dev/null | grep "redirect to :443" || '
            'iptables -t nat -S PREROUTING 2>/dev/null | grep "REDIRECT --to-ports 443" || true',
        )
        print(f'  UDP 跳跃: {"✅ " + nat_hop.splitlines()[0].strip() if nat_hop else "⚪ 未启用"}')

        print('\n🇯🇵 日本家宽网关 (自动池 + 钉死入口)')
        jp_gw = (run(client, 'systemctl is-active vpngate-gw 2>/dev/null') or 'inactive').splitlines()[0]
        jp_edge = (run(client, 'systemctl is-active vpngate-edge 2>/dev/null') or 'inactive').splitlines()[0]
        jp_wd = (run(client, 'systemctl is-active vpngate-watchdog.timer 2>/dev/null') or 'inactive').splitlines()[0]
        print(f'  网关核心: {"✅" if jp_gw == "active" else "❌"} vpngate-gw={jp_gw} / vpngate-edge={jp_edge} / watchdog={jp_wd}')
        jp_info_py = (
            "import json, os\n"
            "sec_p = '/opt/vpngate-gw/edge/secrets.json'\n"
            "st_p = '/opt/vpngate-gw/harvest_state.json'\n"
            "wd_p = '/opt/vpngate-gw/.watchdog_state.json'\n"
            "if os.path.exists(sec_p):\n"
            "    s = json.load(open(sec_p))\n"
            "    print('EDGE:', s.get('domain',''), s.get('edge_port',''))\n"
            "if os.path.exists(st_p):\n"
            "    st = json.load(open(st_p))\n"
            "    pin = st.get('pinned_by_country', {}).get('JP', {})\n"
            "    ip = pin.get('ip', '')\n"
            "    rc = st.get('risk_cache', {}).get(ip, {})\n"
            "    risk = rc.get('score') if isinstance(rc, dict) else rc\n"
            "    print('PIN:', ip, f'risk={risk}%' if risk is not None else 'risk=N/A')\n"
            "if os.path.exists(wd_p):\n"
            "    w = json.load(open(wd_p))\n"
            "    print('WD:', f'health_fails={w.get(\"health_fails\",0)} pinned_dead={w.get(\"pinned_dead\",0)}')\n"
        )
        jp_meta = run(client, f'python3 -c {shlex.quote(jp_info_py)} 2>/dev/null')
        for line in jp_meta.splitlines():
            if line.startswith('EDGE:'):
                print(f'  加密入口: VLESS+WS+TLS 1.3 ({line[5:].strip()})')
            elif line.startswith('PIN:'):
                print(f'  当前钉死: {line[4:].strip()}')
            elif line.startswith('WD:'):
                print(f'  探活状态: {line[3:].strip()}')
        ss_bind = run(client, 'ss -tulnp 2>/dev/null | grep -E "18443|18444" || true')
        if ss_bind:
            safe_loopback = all('127.0.0.1:' in l for l in ss_bind.splitlines())
            print(f'  后端隔离: {"✅ 仅 127.0.0.1（零裸 SS 暴露）" if safe_loopback else "⚠️ 检测到非回环监听"}')
        last_harv = run(client, 'grep "harvest done\\[JP\\]" /opt/vpngate-gw/harvest.log 2>/dev/null | tail -n 1 || true')
        if last_harv:
            print(f'  最近收割: {last_harv}')

        print('\n📡 统一四节点订阅服务')
        sub = (run(client, 'systemctl is-active sub-server 2>/dev/null') or 'inactive').splitlines()[0]
        print(f'  服务状态: {"✅" if sub == "active" else "❌"} {sub}')
        ping = run(client, f'curl -s --max-time 5 http://127.0.0.1:{sub_port}/ping')
        print(f'  HTTP  (:{sub_port}): {"✅" if ping == "pong" else "❌"} {ping or "无响应"}')
        if tls_port:
            ping_tls = run(client, f'curl -sk --tlsv1.3 --max-time 5 https://127.0.0.1:{tls_port}/ping')
            print(f'  HTTPS (:{tls_port}): {"✅" if ping_tls == "pong" else "❌"} {ping_tls or "无响应"}')

        print('\n👤 已启用客户端 (subId)')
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
            "                print(f'  • {email}: {sub_id}')\n"
            "    conn.close()\n"
            "except Exception:\n"
            "    pass\n"
        )
        users = run(client, f'python3 -c {shlex.quote(py_code)} {shlex.quote(db_path)} 2>/dev/null')
        print(users if users.strip() else '  暂无用户')

        print('\n📜 最近日志')
        logs = run(client, 'journalctl -u sub-server -n 5 --no-pager 2>/dev/null')
        for line in logs.splitlines():
            print(f'  {line}')

        print('\n' + '=' * 55)
        if tls_port and hy2_domain:
            print(f'🔒 HTTPS 订阅: https://{hy2_domain}:{tls_port}/sub/<subId>')
        print(f'📡 HTTP  订阅: http://{server_ip}:{sub_port}/sub/<subId>')
        print('=' * 55)
    finally:
        client.close()


if __name__ == '__main__':
    main()
