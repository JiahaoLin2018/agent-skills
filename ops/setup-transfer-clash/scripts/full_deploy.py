#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VPS 一键部署脚本
自动完成：安装 3x-ui + 开启 BBR + 部署/更新订阅服务

用法:
  python3 full_deploy.py                # 交互式全流程部署
  python3 full_deploy.py --only-sub     # 仅更新订阅服务（保留原端口与配置）
  python3 full_deploy.py --new-port     # 部署时强制重新生成随机端口
"""

import argparse
import getpass
import os
import random
import re
import shlex
import sys
import time
import paramiko

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REMOTE_DIR = '/opt/sub-server'
SERVICE_FILE = '/etc/systemd/system/sub-server.service'


def parse_args():
    parser = argparse.ArgumentParser(description='VPS 一键部署：3x-ui + BBR + Clash 订阅服务')
    parser.add_argument('--host', help='服务器 IP 或域名')
    parser.add_argument('--port', type=int, help='SSH 端口（默认 22）')
    parser.add_argument('--user', help='SSH 用户名（默认 root）')
    parser.add_argument('--key', help='SSH 私钥路径（可选，不传则优先尝试默认密钥或密码）')
    parser.add_argument('--only-sub', action='store_true', help='仅部署/更新订阅服务，跳过 3x-ui 与 BBR')
    parser.add_argument('--new-port', action='store_true', help='强制生成新的随机订阅端口（默认复用已有端口）')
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

    if args.port:
        port = str(args.port)
    else:
        port = input('  SSH 端口 [22]: ').strip() or '22'

    user = args.user or (input('  用户名 [root]: ').strip() or 'root')
    key_file = args.key

    password = ''
    if not key_file:
        password = getpass.getpass('  密码 [留空则尝试 SSH 密钥]: ').strip()

    return {
        'VPS_HOST': host,
        'VPS_SSH_PORT': int(port),
        'VPS_USER': user,
        'VPS_PASSWORD': password,
        'VPS_KEY_FILE': os.path.expanduser(key_file) if key_file else None,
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


def parse_kv_config(raw_text):
    """解析 KEY=VALUE 格式的远程配置文本"""
    config = {}
    for line in raw_text.splitlines():
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            k, _, v = line.partition('=')
            config[k.strip()] = v.strip()
    return config


def pick_available_port(client):
    """生成在远程服务器上未被占用的随机端口（10000-65535）"""
    used_raw = run(client, "ss -tlnH 2>/dev/null | awk '{print $4}'", timeout=10, silent=True)
    used_ports = set()
    for token in used_raw.splitlines():
        match = re.search(r':(\d+)$', token.strip())
        if match:
            used_ports.add(int(match.group(1)))

    for _ in range(50):
        candidate = random.randint(10000, 65535)
        if candidate not in used_ports:
            return str(candidate)
    return str(random.randint(10000, 65535))


def make_systemd_service():
    """生成 systemd 服务文件"""
    return b"""\
[Unit]
Description=Clash Subscription Service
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


def make_server_config(server_ip, sub_port, db_path='/etc/x-ui/x-ui.db', existing=None):
    """生成服务器端配置文件，尽量保留用户已自定义的限流/反代参数"""
    existing = existing or {}
    merged = {
        'SERVER_IP': server_ip,
        'SUB_PORT': sub_port,
        'DB_PATH': db_path,
        'LOG_FILE': existing.get('LOG_FILE', '/opt/sub-server/sub.log'),
        'REQUEST_TIMEOUT': existing.get('REQUEST_TIMEOUT', '10'),
        'RATE_LIMIT': existing.get('RATE_LIMIT', '10'),
        'RATE_WINDOW': existing.get('RATE_WINDOW', '60'),
        'TRUSTED_PROXIES': existing.get('TRUSTED_PROXIES', '127.0.0.1,::1'),
    }
    return ''.join(f'{k}={v}\n' for k, v in merged.items()).encode('utf-8')


def detect_os(client):
    """检测操作系统类型"""
    out = run(client, 'cat /etc/os-release 2>/dev/null | head -5', timeout=10, silent=True)
    lower = out.lower()
    if 'debian' in lower or 'ubuntu' in lower:
        return 'debian'
    if 'centos' in lower or 'rhel' in lower or 'rocky' in lower or 'almalinux' in lower:
        return 'centos'
    return 'debian'


def detect_db_path(client):
    """自动检测 3x-ui SQLite 数据库路径"""
    default_db = '/etc/x-ui/x-ui.db'
    db_check = run(client, f'test -f {default_db} && echo OK || echo NOT_FOUND', silent=True)
    if db_check.strip() == 'OK':
        return default_db
    alt_db = run(client, 'find /etc/x-ui /usr/local/x-ui -name "x-ui.db" 2>/dev/null | head -1', silent=True)
    return alt_db.strip() or default_db


def get_xui_panel_info(client, db_path):
    """从 x-ui.db 读取真实面板端口与路径，失败时回退默认值"""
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
    out = run(
        client,
        f'python3 -c {shlex.quote(py_code)} {shlex.quote(db_path)} 2>/dev/null',
        timeout=15,
        silent=True,
    )
    lines = out.splitlines()
    port = lines[0].strip() if len(lines) >= 1 and lines[0].strip() else '2053'
    base_path = lines[1].strip() if len(lines) >= 2 and lines[1].strip() else '/'
    if not base_path.startswith('/'):
        base_path = '/' + base_path
    return port, base_path


def install_3xui(client):
    """安装 3x-ui，返回 success"""
    print('\n' + '=' * 55)
    print('  [1/4] 安装 3x-ui')
    print('=' * 55)

    status = run(client, 'systemctl is-active x-ui 2>/dev/null || echo "NOT_INSTALLED"', silent=True)
    if status.strip() == 'active':
        print('  3x-ui 已安装且运行中，跳过安装')
        return True

    has_xui = run(client, 'which x-ui 2>/dev/null || echo "NO"', silent=True)
    if 'x-ui' in has_xui:
        print('  3x-ui 已安装，尝试启动...')
        run(client, 'systemctl start x-ui', timeout=30)
        time.sleep(3)
        status = run(client, 'systemctl is-active x-ui 2>/dev/null || echo "inactive"', silent=True)
        if status.strip() == 'active':
            print('  3x-ui 启动成功')
            return True

    print('  正在安装 3x-ui，请耐心等待（约 2-5 分钟）...')
    install_cmd = 'bash <(curl -Ls https://raw.githubusercontent.com/MHSanaei/3x-ui/master/install.sh)'
    run(client, f'yes "" | {install_cmd}', desc='下载并安装 3x-ui', timeout=600, check=True)
    time.sleep(5)

    status = run(client, 'systemctl is-active x-ui 2>/dev/null || echo "inactive"', silent=True)
    if status.strip() == 'active':
        print('  ✅ 3x-ui 安装成功')
        return True

    print('  ⚠️ 3x-ui 安装可能需要交互，请手动执行：')
    print('     bash <(curl -Ls https://raw.githubusercontent.com/MHSanaei/3x-ui/master/install.sh)')
    return False


def _kernel_supports_bbr(kernel_str):
    match = re.match(r'^(\d+)\.(\d+)', kernel_str.strip())
    if not match:
        return True
    major, minor = int(match.group(1)), int(match.group(2))
    return (major, minor) >= (4, 9)


def enable_bbr(client):
    """开启 BBR（使用独立的 /etc/sysctl.d/99-bbr.conf，幂等不重复追加）"""
    print('\n' + '=' * 55)
    print('  [2/4] 开启 BBR')
    print('=' * 55)

    kernel = run(client, 'uname -r', silent=True)
    print(f'  内核版本: {kernel}')

    if not _kernel_supports_bbr(kernel):
        print('  ⚠️ 内核版本低于 4.9，不支持原生 BBR，已跳过')
        return False

    current = run(client, 'sysctl -n net.ipv4.tcp_congestion_control 2>/dev/null', silent=True)
    if 'bbr' in current.lower():
        print('  BBR 已开启，跳过配置')
        return True

    bbr_conf = (
        'net.core.default_qdisc=fq\n'
        'net.ipv4.tcp_congestion_control=bbr\n'
    )
    run(
        client,
        f'printf %s {shlex.quote(bbr_conf)} > /etc/sysctl.d/99-bbr.conf && sysctl --system >/dev/null 2>&1 || sysctl -p /etc/sysctl.d/99-bbr.conf',
        desc='写入并应用 BBR 配置',
    )

    verify = run(client, 'sysctl -n net.ipv4.tcp_congestion_control 2>/dev/null', silent=True)
    if 'bbr' in verify.lower():
        print('  ✅ BBR 开启成功')
        return True

    print(f'  ⚠️ BBR 开启失败，当前: {verify}')
    return False


def open_firewall_port(client, port):
    """按系统防火墙类型放行 TCP 端口（ufw / firewalld / iptables）"""
    has_ufw = run(client, 'which ufw 2>/dev/null', silent=True)
    if has_ufw.strip():
        run(client, f'ufw allow {port}/tcp comment "Clash Sub" 2>/dev/null', silent=True)
        return

    has_firewalld = run(client, 'systemctl is-active firewalld 2>/dev/null', silent=True)
    if has_firewalld.strip() == 'active':
        run(client, f'firewall-cmd --permanent --add-port={port}/tcp && firewall-cmd --reload', silent=True)
        return

    run(
        client,
        f'iptables -C INPUT -p tcp --dport {port} -j ACCEPT 2>/dev/null || '
        f'iptables -I INPUT -p tcp --dport {port} -j ACCEPT',
        silent=True,
    )


def deploy_sub_service(client, sftp, force_new_port=False):
    """部署/更新订阅服务，返回 (server_ip, sub_port, db_path) 或 (None, None, None)"""
    print('\n' + '=' * 55)
    print('  [3/4] 部署订阅服务')
    print('=' * 55)

    # 读取已有配置（重装/升级时保留原端口与自定义参数，避免现有订阅地址失效）
    existing_raw = run(client, f'cat {REMOTE_DIR}/config.conf 2>/dev/null', silent=True)
    existing_cfg = parse_kv_config(existing_raw)

    # 获取服务器公网 IP
    print('  获取服务器公网 IP...')
    server_ip = run(
        client,
        'curl -4 -s --max-time 10 ifconfig.me 2>/dev/null || curl -4 -s --max-time 10 ip.sb 2>/dev/null',
        silent=True,
    ).strip()
    if not server_ip and existing_cfg.get('SERVER_IP'):
        server_ip = existing_cfg['SERVER_IP']

    if not server_ip:
        print('  ❌ 无法获取公网 IP')
        return None, None, None

    print(f'  公网 IP: {server_ip}')

    # 决定订阅端口：默认复用已有端口，首次部署或 --new-port 时随机生成未占用端口
    if not force_new_port and existing_cfg.get('SUB_PORT', '').isdigit():
        sub_port = existing_cfg['SUB_PORT']
        print(f'  订阅端口: {sub_port} (复用已有端口，原订阅链接无需修改)')
    else:
        sub_port = pick_available_port(client)
        print(f'  订阅端口: {sub_port} (随机生成)')

    # 检测 x-ui 数据库路径
    db_path = detect_db_path(client)
    print(f'  数据库路径: {db_path}')

    # 创建目录
    run(client, f'mkdir -p {REMOTE_DIR}', silent=True)

    # 上传脚本
    print('  上传订阅服务脚本...')
    local_script = os.path.join(SCRIPT_DIR, 'sub_server.py')
    if not os.path.exists(local_script):
        print(f'  ❌ 脚本文件不存在: {local_script}')
        return None, None, None

    with open(local_script, 'rb') as f:
        script_content = f.read()
    with sftp.open(f'{REMOTE_DIR}/sub_server.py', 'wb') as f:
        f.write(script_content)
    run(client, f'chmod 755 {REMOTE_DIR}/sub_server.py', silent=True)

    # 上传配置
    with sftp.open(f'{REMOTE_DIR}/config.conf', 'wb') as f:
        f.write(make_server_config(server_ip, sub_port, db_path, existing=existing_cfg))
    run(client, f'chmod 600 {REMOTE_DIR}/config.conf', silent=True)

    # 安装 systemd 服务
    print('  创建 systemd 服务...')
    with sftp.open(SERVICE_FILE, 'wb') as f:
        f.write(make_systemd_service())
    run(client, 'systemctl daemon-reload', silent=True)
    run(client, 'systemctl enable sub-server', silent=True)

    # 开放防火墙端口
    print(f'  开放端口 {sub_port}...')
    open_firewall_port(client, sub_port)

    # 启动服务
    print('  启动服务...')
    run(client, 'systemctl restart sub-server', silent=True)
    time.sleep(2)

    # 验证
    status = run(client, 'systemctl is-active sub-server 2>/dev/null', silent=True)
    if status.strip() == 'active':
        ping = run(client, f'curl -s --max-time 5 http://127.0.0.1:{sub_port}/ping', silent=True)
        if ping == 'pong':
            print('  ✅ 订阅服务部署成功')
            return server_ip, sub_port, db_path
        print(f'  ⚠️ 服务运行但健康检查失败: {ping}')
    else:
        print('  ❌ 服务启动失败')
        run(client, 'journalctl -u sub-server -n 20 --no-pager', desc='查看错误日志')

    return server_ip, sub_port, db_path


def get_users(client, db_path):
    """从 3x-ui 数据库获取已配置 subId 的用户列表"""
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
    users = run(
        client,
        f'python3 -c {shlex.quote(py_code)} {shlex.quote(db_path)} 2>/dev/null',
        silent=True,
    )
    result = []
    for line in users.strip().splitlines():
        if '|' in line:
            email, sub_id = line.split('|', 1)
            result.append((email, sub_id))
    return result


def print_deploy_report(client, server_ip, sub_port, db_path):
    """打印部署报告"""
    hostname = run(client, 'hostname', silent=True)
    os_info = run(
        client,
        'grep "^PRETTY_NAME=" /etc/os-release 2>/dev/null | cut -d= -f2- | tr -d \'"\'',
        silent=True,
    )
    kernel = run(client, 'uname -r', silent=True)

    xui_status = run(client, 'systemctl is-active x-ui 2>/dev/null || echo "inactive"', silent=True)
    sub_status = run(client, 'systemctl is-active sub-server 2>/dev/null || echo "inactive"', silent=True)
    bbr_status = run(client, 'sysctl -n net.ipv4.tcp_congestion_control 2>/dev/null', silent=True)

    panel_port, panel_path = get_xui_panel_info(client, db_path)
    users = get_users(client, db_path)

    print('\n' + '=' * 55)
    print('  ✅ 部署完成! — 部署报告')
    print('=' * 55)

    print('\n📋 服务器信息')
    print(f'  服务器 IP: {server_ip}')
    print(f'  主机名: {hostname}')
    print(f'  操作系统: {os_info or "Unknown"}')
    print(f'  内核版本: {kernel}')

    print('\n🔧 服务状态')
    xui_icon = '✅' if xui_status == 'active' else '❌'
    bbr_icon = '✅' if 'bbr' in bbr_status.lower() else '⚠️'
    sub_icon = '✅' if sub_status == 'active' else '❌'
    print(f'  3x-ui:     {xui_icon} {xui_status} (端口: {panel_port})')
    print(f'  BBR:       {bbr_icon} {bbr_status}')
    print(f'  订阅服务:   {sub_icon} {sub_status} (端口: {sub_port})')

    print('\n📡 订阅信息')
    print(f'  订阅地址: http://{server_ip}:{sub_port}/sub/<subId>')

    print('\n👤 已配置用户')
    if users:
        for email, sub_id in users:
            print(f'  • {email}: http://{server_ip}:{sub_port}/sub/{sub_id}')
    else:
        print('  暂无用户（请在 3x-ui 面板添加）')

    print('\n🌐 管理面板')
    panel_url = f'http://{server_ip}:{panel_port}{panel_path}'
    print(f'  3x-ui: {panel_url}')

    print('\n' + '=' * 55)


def main():
    args = parse_args()

    print('=' * 55)
    print('  🚀 VPS 一键部署工具')
    print('  3x-ui + BBR + Clash 订阅服务')
    print('=' * 55)

    ssh_info = prompt_ssh_info(args)

    print('\n[连接] SSH 连接服务器...')
    try:
        client = connect_ssh(ssh_info)
    except Exception as e:
        print(f'  ❌ 连接失败: {e}')
        sys.exit(1)

    print('  ✅ 连接成功')

    os_type = detect_os(client)
    print(f'  系统类型: {os_type}')

    sftp = client.open_sftp()
    try:
        if not args.only_sub:
            install_3xui(client)
            enable_bbr(client)

        server_ip, sub_port, db_path = deploy_sub_service(
            client, sftp, force_new_port=args.new_port
        )

        if server_ip and sub_port:
            print_deploy_report(client, server_ip, sub_port, db_path)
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
