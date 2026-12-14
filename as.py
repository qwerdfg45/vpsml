import time
import requests
import sys
import subprocess
import os
import socket
import re

# ================= 配置区域 =================
API_KEY = ""  # 你的 Vultr API Key
TEMPLATE_ID = "b2c95332-63f1-4f50-a0a9-03968e3895f3"

SSH_PUBKEY_1 = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFHkoXUdvHByhUCnqSNOr5XZ8AjBwIGLrAVb3D6rs/cU termux"
SSH_PUBKEY_2 = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGqwN2TRFGTC2AZBGng8PXClpYxpX5B7eZ3eEw6g7a7S your_email@example.com"

# 服务器上执行的部署命令 (Sing-box + WARP + 提取 Hysteria2 链接)
REMOTE_DEPLOY_CMD = (
    "PORT=54321 bash <(curl -Ls https://raw.githubusercontent.com/eooce/sing-box/main/sing-box.sh) -i ; "
    "export DEBIAN_FRONTEND=noninteractive ; "
    "wget -N https://gitlab.com/fscarmen/warp/-/raw/main/menu.sh ; "
    "yes '' | bash menu.sh 4 ; "
    "systemctl restart sing-box ; "
    "echo '=== MY-LINK-START ===' ; "
    "grep -rhE 'hysteria2://|hy2://' /root /etc/sing-box 2>/dev/null | head -n 1 ; "
    "echo '=== MY-LINK-END ==='"
)

# Hysteria2 网络优化命令 (在部署完成后执行)
OPTIMIZE_HY2_CMD = (
    # 1. 放大 UDP 缓冲区 (16MB) —— QUIC 高速传输的关键
    "sysctl -w net.core.rmem_max=16777216 ; "
    "sysctl -w net.core.wmem_max=16777216 ; "
    # 2. 开启 BBR + fq —— 为 QUIC 拥塞控制提供底层支持
    "sysctl -w net.core.default_qdisc=fq ; "
    "sysctl -w net.ipv4.tcp_congestion_control=bbr ; "
    # 3. 增大网络设备队列深度 —— 减少 UDP 突发丢包
    "sysctl -w netdev_max_backlog=16384 ; "
    # 4. 持久化到 sysctl.d，重启后仍生效
    "echo 'net.core.rmem_max=16777216' >> /etc/sysctl.d/99-hy2-tuning.conf ; "
    "echo 'net.core.wmem_max=16777216' >> /etc/sysctl.d/99-hy2-tuning.conf ; "
    "echo 'net.core.default_qdisc=fq' >> /etc/sysctl.d/99-hy2-tuning.conf ; "
    "echo 'net.ipv4.tcp_congestion_control=bbr' >> /etc/sysctl.d/99-hy2-tuning.conf ; "
    "echo 'netdev_max_backlog=16384' >> /etc/sysctl.d/99-hy2-tuning.conf ; "
    "sysctl -p /etc/sysctl.d/99-hy2-tuning.conf > /dev/null 2>&1 ; "
    "echo '=== OPTIMIZE-DONE ==='"
)
# ============================================

BASE = "https://api.vultr.com/v2"
HEADERS = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}


def upload_and_get_key_id(pubkey, key_name):
    print(f"⏳ 正在配置 SSH 公钥: {key_name}...")
    r = requests.post(f"{BASE}/ssh-keys", headers=HEADERS, json={"name": key_name, "ssh_key": pubkey})
    if r.status_code == 201:
        print("  ✅ 上传成功")
        return r.json()["ssh_key"]["id"]
    elif r.status_code == 400 and "already exists" in r.text:
        print("  ⚠️ 公钥已存在，查找现有 ID...")
        keys = requests.get(f"{BASE}/ssh-keys", headers=HEADERS).json()["ssh_keys"]
        for k in keys:
            if k["ssh_key"].strip() == pubkey.strip():
                return k["id"]
    print(f"❌ 公钥 {key_name} 配置失败: {r.status_code} - {r.text}")
    sys.exit(1)


def create_instance(ssh_key_ids):
    print("⏳ 正在通过模板创建实例...")
    payload = {
        "region": "atl",
        "template_id": TEMPLATE_ID,
        "backups": "disabled",
        "label": "python-auto-vps",
        "sshkey_id": ssh_key_ids,
    }
    r = requests.post(f"{BASE}/instances", headers=HEADERS, json=payload)
    if r.status_code == 202:
        inst = r.json()["instance"]
        print(f"✅ 实例创建成功，ID: {inst['id']}")
        return inst["id"]
    print(f"❌ 创建失败: {r.status_code} - {r.text}")
    sys.exit(1)


def wait_for_active(instance_id):
    print("⏳ 等待实例开机", end="", flush=True)
    for _ in range(30):
        r = requests.get(f"{BASE}/instances/{instance_id}", headers=HEADERS)
        if r.status_code == 200:
            info = r.json()["instance"]
            if info["status"] == "active" and info.get("v6_main_ip"):
                print("\n🎉 实例已就绪！")
                return info["v6_main_ip"]
        print(".", end="", flush=True)
        time.sleep(10)
    print("\n❌ 实例启动超时。")
    sys.exit(1)


def wait_for_ssh_ready(ipv6, port=22, timeout=120):
    print(f"⏳ 等待 SSH 服务就绪", end="", flush=True)
    start = time.time()
    while time.time() - start < timeout:
        try:
            with socket.create_connection((ipv6, port), timeout=5):
                print("\n✅ SSH 服务已开放！")
                return True
        except (socket.timeout, ConnectionRefusedError, OSError):
            print(".", end="", flush=True)
            time.sleep(5)
    print("\n❌ SSH 等待超时。")
    return False


def copy_to_clipboard(text):
    try:
        if "com.termux" in os.environ.get("PREFIX", ""):
            subprocess.run(["termux-clipboard-set"], input=text.encode("utf-8"), check=True)
        elif sys.platform == "win32":
            subprocess.run(["clip"], input=text.encode("utf-16le"), check=True)
        elif sys.platform == "darwin":
            subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)
        return True
    except Exception:
        return False


if __name__ == "__main__":
    key_id_1 = upload_and_get_key_id(SSH_PUBKEY_1, "termux-key")
    key_id_2 = upload_and_get_key_id(SSH_PUBKEY_2, "windows-key")
    instance_id = create_instance([key_id_1, key_id_2])
    ipv6 = wait_for_active(instance_id)

    if not wait_for_ssh_ready(ipv6):
        sys.exit(1)

    print("\n🚀 开始远程部署 (Sing-box + WARP)...")
    key_path = os.path.expanduser("~/.ssh/id_ed25519")
    ssh_base_cmd = [
        "ssh", "-i", key_path,
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        f"root@{ipv6}",
    ]

    try:
        # 第一步：部署 Sing-box + WARP
        result = subprocess.run(
            ssh_base_cmd + [REMOTE_DEPLOY_CMD],
            capture_output=True, text=True, timeout=400,
        )
        output = result.stdout

        hysteria_link = None
        if "=== MY-LINK-START ===" in output and "=== MY-LINK-END ===" in output:
            start_idx = output.find("=== MY-LINK-START ===") + len("=== MY-LINK-START ===")
            end_idx = output.find("=== MY-LINK-END ===")
            raw_link = output[start_idx:end_idx].strip()
            if raw_link.startswith(("hysteria2://", "hy2://")):
                hysteria_link = raw_link.replace("\r", "").replace("\n", "")
                if "@YOUR_SERVER:" in hysteria_link or "@your_server:" in hysteria_link.lower():
                    hysteria_link = re.sub(r"@[^:]+:", f"@[{ipv6}]:", hysteria_link, count=1)

        # 第二步：执行 Hysteria2 网络优化
        print("\n⚡ 正在应用 Hysteria2 内核网络优化...")
        opt_result = subprocess.run(
            ssh_base_cmd + [OPTIMIZE_HY2_CMD],
            capture_output=True, text=True, timeout=60,
        )
        if "=== OPTIMIZE-DONE ===" in opt_result.stdout:
            print("✅ 内核优化完成 (UDP 缓冲区 16MB / BBR+fq / backlog 16384)")
        else:
            print("⚠️ 优化命令已执行，但未确认结果。")

        print("\n" + "=" * 50)
        if hysteria_link:
            print("🎉 部署成功！\n")
            print(f"\033[35m{hysteria_link}\033[0m\n")
            if copy_to_clipboard(hysteria_link):
                print("📋 Hysteria2 链接已复制到剪贴板。")
        else:
            print("⚠️ 未抓到 Hysteria2 链接，请手动登录检查。")

        print("=" * 50)
        print(f"🌍 IPv6: {ipv6}")
        print(f"🆔 ID: {instance_id}")
        print("⚠️ UDP 端口 (54321-54324) 需在 Vultr 防火墙放行。")
        print("=" * 50)

        print("\n🔗 正在建立 SSH 交互连接...\n")
        time.sleep(2)
        os.execvp("ssh", ssh_base_cmd)

    except subprocess.TimeoutExpired:
        print("\n❌ 执行超时。")
    except Exception as e:
        print(f"\n❌ 异常: {e}")