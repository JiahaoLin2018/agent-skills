#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VPS 服务状态检查脚本
检查 3x-ui、BBR、订阅服务健康状态、已配置用户与近期日志

用法:
  python3 status_check.py
  python3 status_check.py --host 1.2.3.4 --key ~/.ssh/id_ed25519
"""

import argparse
import getpass
import os
import shlex
import sys
import paramiko

REMOTE_CONFIG = '/opt/sub-server/config.conf'


def parse_args():
    parser = argparse.ArgumentParser(description='检查 VPS 3x-ui / BBR / 订阅服务状态')
    parser.add_argument('--host', help='服务器 IP 或域名')
    parser.add_argument('--port', type=int, help='SSH 端口（默认 22）')
    parser.add_argument('--user', help='SSH 用户名（默认 root）')
    parser.add_argument('--key', help='SSH 私钥路径（可选）')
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
    if not key_file:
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

        print('\n🔧 3x-ui')
        xui = run(client, 'systemctl is-active x-ui 2>/dev/null || echo "inactive"')
        print(f'  服务状态: {"✅" if xui == "active" else "❌"} {xui}')

        print('\n🚀 BBR')
        bbr = run(client, 'sysctl -n net.ipv4.tcp_congestion_control 2>/dev/null')
        print(f'  拥塞控制: {"✅" if "bbr" in bbr.lower() else "⚠️"} {bbr}')

        print('\n📡 订阅服务')
        sub = run(client, 'systemctl is-active sub-server 2>/dev/null || echo "inactive"')
        print(f'  服务状态: {"✅" if sub == "active" else "❌"} {sub}')
        print(f'  监听端口: {sub_port}')
        ping = run(client, f'curl -s --max-time 5 http://127.0.0.1:{sub_port}/ping')
        print(f'  健康检查: {"✅" if ping == "pong" else "❌"} {ping or "无响应"}')

        print('\n👤 已配置用户 (subId)')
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
        print(f'📡 订阅地址: http://{server_ip}:{sub_port}/sub/<subId>')
        print('=' * 55)
    finally:
        client.close()


if __name__ == '__main__':
    main()
