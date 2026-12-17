#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Clash 订阅服务 - 部署在 VPS 上
实时读取 3x-ui SQLite 数据库，动态生成 Clash Meta (Mihomo) 原生 YAML：
  - 单节点模式：VLESS-Reality (IP)
  - 双节点模式：Hysteria2 (域名/UDP 端口跳跃 + 高吞吐 QUIC 窗口) + VLESS-Reality (IP 稳定回退)
  - 原生支持 HTTP + HTTPS (TLS 1.3) 双监听，零 Nginx 依赖

订阅链接格式:
  HTTP:  http://<server_ip>:<sub_port>/sub/<3x-ui的subId>
  HTTPS: https://<hy2_domain>:<tls_port>/sub/<3x-ui的subId>
"""

# ═══════════════════════════════════════════════════════════════════
# 📋 CLASH META (MIHOMO) 配置模板
# ═══════════════════════════════════════════════════════════════════

CLASH_CONFIG_TEMPLATE = '''# =================================================================
# 🛡️ CLASH VERGE REV 极简终极毕业版配置文件 (自建单/双节点专属)
# 适用内核: Mihomo (原 Meta) 内核
# 设计理念: 极致清爽 UI / 真实 IP 零维护 (KISS原则) / AI 硬绑定保持稳定 / VPS 带宽保护
# =================================================================

# ==========================================
# 1️⃣ 基础全局设置 (Global Settings)
# ==========================================
# [混合端口] 监听本地 7890 端口，同时支持 HTTP 和 SOCKS5 代理协议
mixed-port: 7890
# [IPv6 开关] 强烈建议 false。国内 IPv6 支持度参差不齐，开启易导致分流乱窜或节点连不上
ipv6: false
# [运行模式] rule 表示按下方设置的规则分流；global 是全代理；direct 是全直连
mode: rule
# [日志级别] info 是最平衡的级别，平时不占用性能，出问题时能看到连接日志
log-level: info
# [统一延迟] true 会在测速时把 TCP 和 TLS 握手时间算进去，测出来的延迟更贴近真实体验
unified-delay: true
# [地理库自动更新] 保持 geosite/geoip 数据库为最新，确保国内直连精准
geodata-mode: true
geo-auto-update: true
geo-update-interval: 24

# ==========================================
# 2️⃣ 流量嗅探 (Sniffer) - 🌟 核心保留
# ==========================================
# [作用] 很多 App (如手机版 ChatGPT) 为了防劫持，会绕过系统 DNS 直接用 IP 发请求。
# 开启嗅探后，内核能从数据包中"闻"出真实的域名，从而让下方的分流规则生效。极大地提升代理精确度。
sniffer:
  enable: true
  sniff:
    TLS:
      ports: [443, 8443]     # 拦截并嗅探 HTTPS 加密流量中的 SNI 域名
    HTTP:
      ports: [80, 8080-8880] # 拦截普通 HTTP 流量提取 Host
    QUIC:
      ports: [443]           # Google 和 Meta 系应用常用的 UDP QUIC 协议
  # [防死循环] 防止嗅探器截获国内特殊 P2P 软件或局域网服务，确保本地网络纯净
  skip-domain:
    - '+.lan'
    - '+.local'
    - '+.oray.com'
    - '+.oray.net'
    - '+.sunlogin.net'

# ==========================================
# 3️⃣ DNS 增强模块 (DNS Module) - 🌟 回归 KISS 原则
# ==========================================
# [优化说明] 彻底移除臃肿的 Fake-IP 模式及上百行的黑名单。
# 恢复使用基础真实 IP 解析，彻底解决局域网断网、向日葵连不上等痛点，实现真正的 0 维护。
dns:
  enable: true
  ipv6: false
  # [系统 Hosts] 继承电脑系统的 hosts 规则，保护本地开发和去广告映射
  use-hosts: true

  # [引导 DNS] 仅用于解析下方 DoH 服务器本身的域名
  default-nameserver:
    - 223.5.5.5
    - 119.29.29.29

  # [节点域名 DNS] 用于解析 Hysteria2 节点域名，优先走国内稳定 DNS，避免死锁
  proxy-server-nameserver:
    - 223.5.5.5
    - 119.29.29.29

  # [智能策略] 核心精髓：国内域名直接走国内 DNS，速度最快，不走代理
  nameserver-policy:
    "geosite:cn,private": [https://doh.pub/dns-query, https://dns.alidns.com/dns-query]

  # [默认 DNS] 除国内域名外，所有流量默认走海外纯净 DNS（DoH 协议）
  # 配合下方 GEOIP,CN,DIRECT,no-resolve，海外域名直接交由节点远程解析，避免本地阻塞
  nameserver:
    - https://dns.google/dns-query
    - https://1.1.1.1/dns-query

# ==========================================
# 4️⃣ 节点配置 (Proxies)
# ==========================================
proxies:
{{PROXIES}}


# ==========================================
# 5️⃣ 代理组 (Proxy Groups) - 极简模式
# ==========================================
proxy-groups:
  - name: 🔰 节点选择
    type: select
    proxies:
{{GROUP_PROXIES}}

# ==========================================
# 6️⃣ 规则分流 (Rules)
# ==========================================
rules:
  # 0. 🛡️ 强制 P2P 下载流量直连，避免占用 VPS 带宽影响主线路 (核心防御，不可删)
  - PROCESS-NAME,Thunder.exe,DIRECT
  - PROCESS-NAME,Thunder,DIRECT
  - PROCESS-NAME,qBittorrent.exe,DIRECT
  - PROCESS-NAME,qBittorrent,DIRECT
  - PROCESS-NAME,BitComet.exe,DIRECT
  - PROCESS-NAME,BitComet,DIRECT
  - PROCESS-NAME,Transmission.exe,DIRECT
  - PROCESS-NAME,Transmission,DIRECT
  - PROCESS-NAME,aria2c.exe,DIRECT
  - PROCESS-NAME,aria2c,DIRECT
  - PROCESS-NAME,fdm.exe,DIRECT
  - PROCESS-NAME,fdm,DIRECT
  - PROCESS-NAME,uTorrent.exe,DIRECT
  - PROCESS-NAME,uTorrent,DIRECT
  - PROCESS-NAME,WebTorrent.exe,DIRECT
  - PROCESS-NAME,WebTorrent,DIRECT

  # 1. ⚔️ 协议降级：拒绝客户端访问目标站点的 UDP 443 (QUIC)，强迫走稳定 TCP
  # (注：此规则仅针对目标网站流量，不影响 Mihomo 与 VPS 之间的 Hysteria2 UDP 隧道)
  - AND,((NETWORK,UDP),(DST-PORT,443)),REJECT

  # 2. 🏠 局域网直连 (防止内网设备互访走代理)
  - GEOIP,lan,DIRECT,no-resolve

  # 3. 🤖 AI 与 Google 专项硬绑定 VLESS-Reality (TCP 最稳，防 UDP 抖动或手滑切 DIRECT 导致 IP 跳动)
  - DOMAIN-SUFFIX,openai.com,VLESS-Reality
  - DOMAIN-SUFFIX,chatgpt.com,VLESS-Reality
  - DOMAIN-SUFFIX,oaistatic.com,VLESS-Reality
  - DOMAIN-SUFFIX,oaiusercontent.com,VLESS-Reality
  - DOMAIN-SUFFIX,anthropic.com,VLESS-Reality
  - DOMAIN-SUFFIX,claude.ai,VLESS-Reality
  - DOMAIN-SUFFIX,datadoghq.com,VLESS-Reality
  - DOMAIN-SUFFIX,googleapis.com,VLESS-Reality
  - DOMAIN-SUFFIX,google.com,VLESS-Reality
  - DOMAIN-SUFFIX,gstatic.com,VLESS-Reality
  - DOMAIN-SUFFIX,googleusercontent.com,VLESS-Reality
  - DOMAIN-SUFFIX,gemini.google.com,VLESS-Reality
  - DOMAIN-SUFFIX,aistudio.google.com,VLESS-Reality
  - DOMAIN-SUFFIX,ai.google.dev,VLESS-Reality
  - DOMAIN-SUFFIX,perplexity.ai,VLESS-Reality
  - DOMAIN-SUFFIX,poe.com,VLESS-Reality

  # 3.5 📱 Google Play & 下载 CDN 走节点选择 (支持 Hysteria2 满速下载)
  # 防止 redirector.gvt1.com / googleapis.cn 命中 geosite:cn 走国内直连后分配中国 GGC 节点，
  # 而后续 *.xn--ngstr-lra8j.com 走海外 VPS 连不上中国节点导致下载 0 速度死锁
  - DOMAIN-SUFFIX,gvt1.com,🔰 节点选择
  - DOMAIN-SUFFIX,gvt2.com,🔰 节点选择
  - DOMAIN-SUFFIX,gvt3.com,🔰 节点选择
  - DOMAIN-SUFFIX,ggpht.com,🔰 节点选择
  - DOMAIN-SUFFIX,xn--ngstr-lra8j.com,🔰 节点选择
  - DOMAIN-SUFFIX,googleapis.cn,🔰 节点选择
  - DOMAIN-SUFFIX,dl.google.com,🔰 节点选择

  # 4. 🇨🇳 国内直连兜底 (域名优先 + 纯 IP 兜底)
  # [内网/私有域名] 匹配 .local、.lan 等局域网私有域名，直接走本地
  - GEOSITE,private,DIRECT
  # [国内域名库] 按域名直接放行绝大多数国内网站 (如 qq/baidu/bilibili/taobao)，无需 DNS 解析，响应最快
  - GEOSITE,cn,DIRECT
  # [国内纯 IP 兜底] 专用于拦截直接连国内 IP 的流量 (如向日葵、游戏、直连 IP 客户端)
  # ⚠️ 保留 no-resolve：跳过域名不做本地 DNS 查询，防止海外域名触发被墙的 DoH 导致卡顿或超时
  - GEOIP,CN,DIRECT,no-resolve

  # 5. 🌐 终极兜底 (未命中以上所有规则的海外流量，默认走当前选中节点)
  - MATCH,🔰 节点选择
'''

# ═══════════════════════════════════════════════════════════════════
# 节点配置模板 - 字符串字段强制加引号，避免纯数字/十六进制被 YAML 误解析
# ═══════════════════════════════════════════════════════════════════

VLESS_PROXY_TEMPLATE = '''  - name: "VLESS-Reality"
    type: vless
    server: "{server}"
    port: {port}
    uuid: "{uuid}"
    cipher: auto
    tls: true
    udp: true                    # 开启 UDP 支持 (用于语音通话/视频流/打游戏)
    flow: "{flow}"               # Vision 流控：减少 TLS 握手开销，防主动探测，目前 VLESS 最优解
    servername: "{servername}"   # SNI 伪装域名：必须与服务端 3x-ui 的 serverNames 完全一致
    network: "{network}"
    packet-encoding: xudp
    reality-opts:
      public-key: "{public_key}"
      short-id: "{short_id}"
    client-fingerprint: "{fingerprint}"  # 模拟 Chrome 浏览器指纹，防止特征识别'''

# ═══════════════════════════════════════════════════════════════════
# 程序主体
# ═══════════════════════════════════════════════════════════════════

import json
import logging
import os
import random
import re
import signal
import socket
import sqlite3
import ssl
import threading
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from time import time
from urllib.parse import quote, urlparse

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.conf')
SUB_ID_PATTERN = re.compile(r'^[A-Za-z0-9_-]{1,64}$')
MAX_RATE_LIMIT_IPS = 10000


def random_port():
    """生成5位随机端口（10000-65535）"""
    return str(random.randint(10000, 65535))


def load_config(path):
    """读取 KEY=VALUE 格式的配置文件"""
    config = {}
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    key, _, value = line.partition('=')
                    config[key.strip()] = value.strip()
    return config


def init_config():
    """初始化配置文件：不存在则创建，存在则读取"""
    defaults = {
        'SUB_PORT': random_port(),
        'DB_PATH': '/etc/x-ui/x-ui.db',
        'SERVER_IP': '',
        'PROFILE_NAME': 'Buddy',
        'LOG_FILE': '/opt/sub-server/sub.log',
        'REQUEST_TIMEOUT': '10',
        'RATE_LIMIT': '10',
        'RATE_WINDOW': '60',
        'TRUSTED_PROXIES': '127.0.0.1,::1',
        # Hysteria2 可选配置（填写 HY2_PASSWORD 后自动开启双节点下发）
        'HY2_DOMAIN': '',
        'HY2_PORT': '443',
        'HY2_PORTS': '20000-50000',
        'HY2_PASSWORD': '',
        'HY2_UP_MBPS': '50',
        'HY2_DOWN_MBPS': '200',
        'HY2_SKIP_CERT_VERIFY': 'false',
        'HY2_SNI': '',
        # 可选 HTTPS (TLS 1.3) 双监听配置
        'TLS_PORT': '',
        'TLS_CERT': '',
        'TLS_KEY': '',
    }
    if not os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            for key, value in defaults.items():
                f.write(f'{key}={value}\n')
        return defaults
    return load_config(CONFIG_FILE)


def _as_bool(val, default=False):
    if val is None or val == '':
        return default
    return str(val).strip().lower() in ('1', 'true', 'yes', 'on')


# 加载配置
_raw = init_config()

# 环境变量可覆盖配置文件
for key in [
    'SERVER_IP', 'SUB_PORT', 'DB_PATH', 'PROFILE_NAME', 'LOG_FILE',
    'REQUEST_TIMEOUT', 'RATE_LIMIT', 'RATE_WINDOW', 'TRUSTED_PROXIES',
    'HY2_DOMAIN', 'HY2_PORT', 'HY2_PORTS', 'HY2_PASSWORD',
    'HY2_UP_MBPS', 'HY2_DOWN_MBPS', 'HY2_SKIP_CERT_VERIFY', 'HY2_SNI',
    'TLS_PORT', 'TLS_CERT', 'TLS_KEY',
]:
    if key in os.environ:
        _raw[key] = os.environ[key]

CONFIG = {
    'port':                 int(_raw.get('SUB_PORT', random_port())),
    'db_path':              _raw.get('DB_PATH', '/etc/x-ui/x-ui.db'),
    'server_ip':            _raw.get('SERVER_IP', ''),
    'profile_name':         _raw.get('PROFILE_NAME', 'Buddy') or 'Buddy',
    'log_file':             _raw.get('LOG_FILE', '/opt/sub-server/sub.log'),
    'request_timeout':      int(_raw.get('REQUEST_TIMEOUT', 10)),
    'rate_limit':           int(_raw.get('RATE_LIMIT', 10)),
    'rate_window':          int(_raw.get('RATE_WINDOW', 60)),
    'trusted_proxies': {
        ip.strip() for ip in _raw.get('TRUSTED_PROXIES', '127.0.0.1,::1').split(',')
        if ip.strip()
    },
    'hy2_domain':           _raw.get('HY2_DOMAIN', '').strip(),
    'hy2_port':             int(_raw.get('HY2_PORT') or 443),
    'hy2_ports':            _raw.get('HY2_PORTS', '').strip(),
    'hy2_password':         _raw.get('HY2_PASSWORD', '').strip(),
    'hy2_up_mbps':          _raw.get('HY2_UP_MBPS', '50').strip() or '50',
    'hy2_down_mbps':        _raw.get('HY2_DOWN_MBPS', '200').strip() or '200',
    'hy2_skip_cert_verify': _as_bool(_raw.get('HY2_SKIP_CERT_VERIFY', 'false')),
    'hy2_sni':              _raw.get('HY2_SNI', '').strip(),
    'tls_port':             int(_raw['TLS_PORT']) if _raw.get('TLS_PORT', '').isdigit() else 0,
    'tls_cert':             _raw.get('TLS_CERT', '').strip(),
    'tls_key':              _raw.get('TLS_KEY', '').strip(),
}

# 速率限制：线程安全滑动窗口 + 定期清理防内存泄漏
_rate_lock = threading.Lock()
request_history = defaultdict(deque)

# 日志配置（带滚动切割，防止长期运行写满磁盘）
log_dir = os.path.dirname(CONFIG['log_file'])
if log_dir:
    os.makedirs(log_dir, exist_ok=True)

_handlers = [logging.StreamHandler()]
try:
    _handlers.insert(
        0,
        RotatingFileHandler(
            CONFIG['log_file'],
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding='utf-8',
        ),
    )
except OSError:
    pass

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)s %(message)s',
    handlers=_handlers,
)
log = logging.getLogger(__name__)


def check_rate_limit(ip):
    """线程安全的滑动窗口速率限制：每个 IP 在 window 秒内最多 limit 次请求"""
    limit = CONFIG.get('rate_limit', 10)
    window = CONFIG.get('rate_window', 60)
    now = time()

    with _rate_lock:
        if len(request_history) > MAX_RATE_LIMIT_IPS:
            stale_ips = [
                k for k, q in request_history.items()
                if not q or now - q[-1] > window
            ]
            for k in stale_ips:
                del request_history[k]

        history = request_history[ip]
        while history and now - history[0] > window:
            history.popleft()

        if len(history) >= limit:
            return False

        history.append(now)
        return True


def validate_sub_id(sub_id):
    """严格校验 subId 格式（仅允许字母/数字/下划线/短横线，长度 1-64）"""
    return bool(sub_id and SUB_ID_PATTERN.match(sub_id))


def yaml_escape(value):
    """转义双引号 YAML 字符串中的反斜杠与双引号"""
    return str(value).replace('\\', '\\\\').replace('"', '\\"')


# ────────────────────────────────────────────────
# 数据读取层
# ────────────────────────────────────────────────

def _connect_db_readonly(db_path):
    """以只读模式打开 3x-ui SQLite 数据库，避免干扰面板写入或误建空库"""
    uri = f'file:{quote(db_path)}?mode=ro'
    return sqlite3.connect(uri, uri=True, timeout=5)


def get_subscription_data(sub_id):
    """根据 subId 查询已启用的用户信息、入站配置及流量统计"""
    if not os.path.exists(CONFIG['db_path']):
        raise FileNotFoundError(f"数据库不存在: {CONFIG['db_path']}")

    conn = _connect_db_readonly(CONFIG['db_path'])
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT
                json_extract(c.value, '$.id') AS uuid,
                json_extract(c.value, '$.email') AS email,
                json_extract(c.value, '$.flow') AS flow,
                i.port,
                i.stream_settings
            FROM inbounds i,
                 json_each(json_extract(i.settings, '$.clients')) c
            WHERE i.protocol = 'vless'
              AND i.enable = 1
              AND COALESCE(json_extract(c.value, '$.enable'), 1) != 0
              AND json_extract(i.stream_settings, '$.security') = 'reality'
              AND json_extract(c.value, '$.subId') = ?
            LIMIT 1
        """, (sub_id,))
        row = cursor.fetchone()
        if not (row and row[0]):
            return None

        result = {
            'uuid': row[0],
            'email': row[1] or '',
            'flow': row[2] or 'xtls-rprx-vision',
            'port': row[3],
            'stream_settings': row[4],
            'traffic': None,
        }

        if result['email']:
            try:
                cursor.execute("""
                    SELECT up, down, total, expiry_time
                    FROM client_traffics
                    WHERE email = ?
                    LIMIT 1
                """, (result['email'],))
                trow = cursor.fetchone()
                if trow:
                    result['traffic'] = {
                        'up': int(trow[0] or 0),
                        'down': int(trow[1] or 0),
                        'total': int(trow[2] or 0),
                        'expiry_time': int(trow[3] or 0),
                    }
            except sqlite3.Error:
                pass

        return result
    finally:
        conn.close()


# ────────────────────────────────────────────────
# 协议解析层
# ────────────────────────────────────────────────

def parse_proxy_config(data):
    """解析 VLESS-Reality 节点配置"""
    try:
        stream = json.loads(data['stream_settings'] or '{}')
    except json.JSONDecodeError as e:
        log.warning(f"JSON 解析失败: {e}")
        return None

    reality = stream.get('realitySettings', {})
    reality_inner = reality.get('settings', {})
    public_key = reality_inner.get('publicKey', '')
    if not public_key:
        return None

    return {
        'server': CONFIG['server_ip'],
        'port': int(data['port']),
        'uuid': data['uuid'],
        'network': stream.get('network', 'tcp'),
        'flow': data['flow'],
        'servername': (reality.get('serverNames') or [''])[0],
        'fingerprint': reality_inner.get('fingerprint', 'chrome'),
        'public_key': public_key,
        'short_id': (reality.get('shortIds') or [''])[0],
    }


def get_hy2_proxy_config():
    """若已配置 Hysteria2，返回其节点配置，否则返回 None"""
    password = CONFIG.get('hy2_password', '')
    if not password:
        return None

    domain = CONFIG.get('hy2_domain', '')
    server = domain or CONFIG['server_ip']
    if not server:
        return None

    sni = CONFIG.get('hy2_sni') or domain or 'bing.com'
    # 无域名（自签证书）默认跳过校验，有真域名则严格校验证书
    skip_verify = CONFIG.get('hy2_skip_cert_verify', False) or (not domain)

    return {
        'server': server,
        'port': CONFIG.get('hy2_port', 443),
        'ports': CONFIG.get('hy2_ports', ''),
        'password': password,
        'up': f"{CONFIG.get('hy2_up_mbps', '50')} Mbps",
        'down': f"{CONFIG.get('hy2_down_mbps', '200')} Mbps",
        'sni': sni,
        'skip_cert_verify': skip_verify,
    }


JP_HOME_SECRETS_PATH = '/opt/vpngate-gw/edge/secrets.json'


def get_jp_home_proxy_config():
    """若本机已部署日本家宽网关（vpngate-edge），返回其入口配置，否则返回 None"""
    if not os.path.exists(JP_HOME_SECRETS_PATH):
        return None
    try:
        with open(JP_HOME_SECRETS_PATH, 'r', encoding='utf-8') as f:
            sec = json.load(f)
        required = ('domain', 'edge_port', 'ws_path', 'uuid_auto', 'uuid_pin_jp')
        if not all(sec.get(k) for k in required):
            return None
        return {
            'domain': str(sec['domain']),
            'port': int(sec['edge_port']),
            'ws_path': str(sec['ws_path']),
            'uuid_auto': str(sec['uuid_auto']),
            'uuid_pin_jp': str(sec['uuid_pin_jp']),
            'skip_cert_verify': bool(sec.get('skip_cert_verify', False)),
        }
    except Exception as e:
        log.warning(f"读取日本家宽网关配置失败，已跳过注入: {e}")
        return None


# ────────────────────────────────────────────────
# YAML 生成层
# ────────────────────────────────────────────────

def format_vless_yaml(proxy):
    """将 VLESS-Reality 节点格式化为 YAML"""
    return VLESS_PROXY_TEMPLATE.format(
        server=yaml_escape(proxy['server']),
        port=proxy['port'],
        uuid=yaml_escape(proxy['uuid']),
        flow=yaml_escape(proxy['flow']),
        servername=yaml_escape(proxy['servername']),
        network=yaml_escape(proxy['network']),
        public_key=yaml_escape(proxy['public_key']),
        short_id=yaml_escape(proxy['short_id']),
        fingerprint=yaml_escape(proxy['fingerprint']),
    )


def format_hy2_yaml(hy2):
    """将 Hysteria2 节点格式化为 YAML（含高吞吐 QUIC 窗口调优）"""
    lines = [
        '  - name: "Hysteria2"',
        '    type: hysteria2',
        f'    server: "{yaml_escape(hy2["server"])}"',
        f'    port: {hy2["port"]}',
    ]
    if hy2.get('ports'):
        lines.append(f'    ports: "{yaml_escape(hy2["ports"])}"')
        lines.append('    hop-interval: 60             # 每 60s 跳跃 UDP 端口，抗运营商晚高峰 QoS')
    lines.extend([
        f'    up: "{yaml_escape(hy2["up"])}"',
        f'    down: "{yaml_escape(hy2["down"])}"',
        f'    password: "{yaml_escape(hy2["password"])}"',
        f'    sni: "{yaml_escape(hy2["sni"])}"',
        f'    skip-cert-verify: {"true" if hy2["skip_cert_verify"] else "false"}',
        '    alpn:',
        '      - h3',
        '    # 大 QUIC 接收窗口：解除高延迟链路下单流 ~3MB/s 瓶颈',
        '    initial-stream-receive-window: 8388608',
        '    max-stream-receive-window: 16777216',
        '    initial-connection-receive-window: 20971520',
        '    max-connection-receive-window: 33554432',
    ])
    return '\n'.join(lines)


def format_jp_home_yaml(jp):
    """将日本家宽网关双入口（自动池 + 钉死）格式化为 VLESS+WS+TLS YAML"""
    domain = yaml_escape(jp['domain'])
    port = jp['port']
    ws_path = yaml_escape(jp['ws_path'])
    uuid_auto = yaml_escape(jp['uuid_auto'])
    uuid_pin_jp = yaml_escape(jp['uuid_pin_jp'])
    skip_verify = 'true' if jp.get('skip_cert_verify') else 'false'
    return '\n'.join([
        '  - name: "🇯🇵 日本家宽-自动池"',
        '    type: vless',
        f'    server: "{domain}"',
        f'    port: {port}',
        f'    uuid: "{uuid_auto}"',
        '    tls: true',
        f'    servername: "{domain}"',
        f'    skip-cert-verify: {skip_verify}',
        '    client-fingerprint: chrome',
        '    udp: false',
        '    network: ws',
        '    ws-opts:',
        f'      path: "{ws_path}"',
        '      headers:',
        f'        Host: "{domain}"',
        '',
        '  - name: "📌 日本家宽-钉死(注册专用)"',
        '    type: vless',
        f'    server: "{domain}"',
        f'    port: {port}',
        f'    uuid: "{uuid_pin_jp}"',
        '    tls: true',
        f'    servername: "{domain}"',
        f'    skip-cert-verify: {skip_verify}',
        '    client-fingerprint: chrome',
        '    udp: false',
        '    network: ws',
        '    ws-opts:',
        f'      path: "{ws_path}"',
        '      headers:',
        f'        Host: "{domain}"',
    ])


def build_clash_yaml(vless_proxy, hy2_proxy=None, jp_home=None):
    """生成 Clash Meta YAML 配置（自动兼容单节点、HY2 双节点与日本家宽节点）"""
    proxy_blocks = []
    group_items = []

    if hy2_proxy:
        proxy_blocks.append(format_hy2_yaml(hy2_proxy))
        group_items.append('      - Hysteria2       # UDP/QUIC 暴力提速，适合晚高峰与 4K/大文件')

    proxy_blocks.append(format_vless_yaml(vless_proxy))
    group_items.append('      - VLESS-Reality   # TCP 443 稳如老狗，AI/办公主力')

    if jp_home:
        proxy_blocks.append(format_jp_home_yaml(jp_home))
        group_items.append('      - "🇯🇵 日本家宽-自动池"         # 日本住宅宽带自动换班（日常侦察/比价）')
        group_items.append('      - "📌 日本家宽-钉死(注册专用)"  # 日本住宅单点钉死 fail-closed（注册/登录）')

    group_items.append('      - DIRECT          # 临时全直连（大文件下载不走 VPS 流量时可切此项）')

    proxies_yaml = '\n\n'.join(proxy_blocks)
    group_yaml = '\n'.join(group_items)
    return (
        CLASH_CONFIG_TEMPLATE
        .replace('{{PROXIES}}', proxies_yaml)
        .replace('{{GROUP_PROXIES}}', group_yaml)
    )


def get_profile_name(user_email=None):
    """生成 profile 名称（过滤换行防响应头注入）"""
    prefix = re.sub(r'[\r\n"]', '', str(CONFIG.get('profile_name', 'Buddy'))).strip() or 'Buddy'
    if user_email:
        safe_email = re.sub(r'[\r\n"]', '', str(user_email)).strip()
        if safe_email:
            return f"{prefix} ({safe_email})"
    return prefix


def format_userinfo_header(traffic):
    """生成标准 Clash Subscription-Userinfo 响应头"""
    if not traffic:
        return None
    parts = [
        f"upload={traffic['up']}",
        f"download={traffic['down']}",
        f"total={traffic['total']}",
    ]
    expiry_ms = traffic.get('expiry_time', 0)
    if expiry_ms > 0:
        parts.append(f"expire={expiry_ms // 1000}")
    return '; '.join(parts)


# ────────────────────────────────────────────────
# 业务逻辑层
# ────────────────────────────────────────────────

def generate_subscription(sub_id):
    """生成订阅配置，返回 (yaml_content, err, user_email, traffic)"""
    data = get_subscription_data(sub_id)
    if not data:
        return None, 'sub_id_not_found', None, None

    vless_proxy = parse_proxy_config(data)
    if not vless_proxy:
        return None, 'no_nodes', None, None

    hy2_proxy = get_hy2_proxy_config()
    jp_home = get_jp_home_proxy_config()
    user_email = data['email']
    parts = []
    if hy2_proxy:
        parts.append('HY2')
    parts.append('Reality')
    if jp_home:
        parts.append('JP家宽x2')
    mode_tag = '+'.join(parts)
    log.info(f"生成订阅 [{mode_tag}]: 邮箱={user_email} UUID={data['uuid'][:8]}...")
    return build_clash_yaml(vless_proxy, hy2_proxy, jp_home), None, user_email, data.get('traffic')


# ────────────────────────────────────────────────
# HTTP / HTTPS 服务层
# ────────────────────────────────────────────────

class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class SubHandler(BaseHTTPRequestHandler):
    """HTTP/HTTPS 请求处理器"""

    protocol_version = 'HTTP/1.1'
    timeout = CONFIG.get('request_timeout', 10)

    def setup(self):
        BaseHTTPRequestHandler.setup(self)
        try:
            self.connection.settimeout(self.timeout)
        except Exception:
            self.close_connection = True

    def handle_one_request(self):
        try:
            BaseHTTPRequestHandler.handle_one_request(self)
        except (ConnectionResetError, BrokenPipeError, socket.timeout, ssl.SSLError):
            self.close_connection = True

    def _get_client_ip(self):
        """仅当请求来自受信任反代时才读取 X-Real-IP / X-Forwarded-For"""
        peer_ip = self.client_address[0]
        if peer_ip in CONFIG['trusted_proxies']:
            forwarded = (
                self.headers.get('X-Real-IP')
                or self.headers.get('X-Forwarded-For', '').split(',')[0].strip()
            )
            if forwarded:
                return forwarded
        return peer_ip

    def do_GET(self):
        try:
            parts = [p for p in urlparse(self.path).path.strip('/').split('/') if p]

            if len(parts) == 2 and parts[0] == 'sub':
                self._handle_sub(parts[1])
            elif len(parts) == 1 and parts[0] == 'ping':
                self._respond(200, b'pong')
            else:
                self._respond(404, b'Not found')

        except (ConnectionResetError, BrokenPipeError, socket.timeout, ssl.SSLError) as e:
            log.debug(f"连接异常 from {self.client_address[0]}: {type(e).__name__}")

    def _handle_sub(self, sub_id):
        client_ip = self._get_client_ip()

        if not check_rate_limit(client_ip):
            log.warning(f"速率限制触发 from {client_ip}")
            self._respond(429, b'Too many requests')
            return

        if not validate_sub_id(sub_id):
            log.warning(f"无效 subId [{sub_id[:32]}] from {client_ip}")
            self._respond(400, b'Invalid subscription ID')
            return

        try:
            content, err, user_email, traffic = generate_subscription(sub_id)
        except Exception as e:
            log.error(f"生成订阅异常: {e}", exc_info=True)
            self._respond(500, b'Internal server error')
            return

        if err == 'sub_id_not_found':
            log.warning(f"未找到 subId [{sub_id}] from {client_ip}")
            self._respond(404, b'Subscription ID not found')
            return
        if err == 'no_nodes':
            log.warning(f"subId [{sub_id}] 无可用节点")
            self._respond(404, b'No nodes found')
            return

        self._send_yaml(content, user_email, traffic)

    def _send_yaml(self, content, user_email=None, traffic=None):
        """发送 YAML 响应"""
        profile = get_profile_name(user_email)
        body = content.encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/yaml; charset=utf-8')
        self.send_header('Content-Disposition', f'attachment; filename={profile}')
        self.send_header('profile-title', profile)
        userinfo = format_userinfo_header(traffic)
        if userinfo:
            self.send_header('Subscription-Userinfo', userinfo)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-cache, no-store')
        self.end_headers()
        self.wfile.write(body)

    def _respond(self, code, body):
        try:
            self.send_response(code)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionResetError, BrokenPipeError, ssl.SSLError):
            pass

    def log_message(self, format, *args):
        pass


def create_https_server():
    """若配置了有效的 TLS_PORT / TLS_CERT / TLS_KEY，创建 TLS 1.3 HTTPS 服务"""
    tls_port = CONFIG.get('tls_port', 0)
    cert_file = CONFIG.get('tls_cert', '')
    key_file = CONFIG.get('tls_key', '')
    if not (tls_port and cert_file and key_file):
        return None
    if not (os.path.exists(cert_file) and os.path.exists(key_file)):
        log.warning(f"TLS 证书文件不存在，跳过 HTTPS 监听: cert={cert_file}, key={key_file}")
        return None

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.load_cert_chain(certfile=cert_file, keyfile=key_file)

    https_server = ReusableThreadingHTTPServer(('0.0.0.0', tls_port), SubHandler)
    https_server.socket = ctx.wrap_socket(https_server.socket, server_side=True)
    return https_server


if __name__ == '__main__':
    if not CONFIG['server_ip']:
        log.error('SERVER_IP 未配置')
        raise SystemExit(1)

    servers = []
    http_port = CONFIG['port']
    http_server = ReusableThreadingHTTPServer(('0.0.0.0', http_port), SubHandler)
    servers.append(('HTTP', http_port, http_server))

    https_server = create_https_server()
    if https_server:
        servers.append(('HTTPS(TLS1.3)', CONFIG['tls_port'], https_server))

    hy2_enabled = bool(get_hy2_proxy_config())
    log.info('=' * 55)
    log.info('Clash 订阅服务启动')
    log.info(f'节点模式: {"双节点 (Hysteria2 + VLESS-Reality)" if hy2_enabled else "单节点 (VLESS-Reality)"}')
    log.info(f'HTTP  订阅: http://{CONFIG["server_ip"]}:{http_port}/sub/<subId>')
    if https_server:
        host_label = CONFIG['hy2_domain'] or CONFIG['server_ip']
        log.info(f'HTTPS 订阅: https://{host_label}:{CONFIG["tls_port"]}/sub/<subId>')
    log.info('=' * 55)

    def _shutdown_handler(signum, _frame):
        log.info(f'收到信号 {signum}，正在停止服务...')
        for _, _, srv in servers:
            threading.Thread(target=srv.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _shutdown_handler)
    signal.signal(signal.SIGINT, _shutdown_handler)

    # 若同时开启 HTTPS，放到后台线程运行，主线程阻塞在 HTTP server
    extra_threads = []
    if https_server:
        t = threading.Thread(target=https_server.serve_forever, name='https-server', daemon=True)
        t.start()
        extra_threads.append(t)

    try:
        http_server.serve_forever()
    finally:
        for _, _, srv in servers:
            srv.server_close()
        for t in extra_threads:
            t.join(timeout=3)
        log.info('服务已停止')
