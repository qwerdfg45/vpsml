import time
import requests
import sys
# ================= 配置区域 =================
API_KEY = ""
TEMPLATE_ID = "b2c95332-63f1-4f50-a0a9-03968e3895f3"

# 钥匙 1：你的 Termux 公钥
SSH_PUBKEY_1 = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFHkoXUdvHByhUCnqSNOr5XZ8AjBwIGLrAVb3D6rs/cU termux"

# 钥匙 2：你的 Windows 电脑公钥 (请替换为你电脑里的真实公钥)
# 如果你电脑还没生成，去 PowerShell 输入 ssh-keygen -t ed25519 生成，然后用 cat ~/.ssh/id_ed25519.pub 查看
SSH_PUBKEY_2 = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGqwN2TRFGTC2AZBGng8PXClpYxpX5B7eZ3eEw6g7a7S your_email@example.com"
# ============================================

BASE = "https://api.vultr.com/v2"
HEADERS = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json"
}

def upload_and_get_key_id(pubkey, key_name):
    """通用函数：上传公钥并获取其 ID，如果已存在则直接返回现有 ID"""
    print(f"⏳ 正在配置 SSH 公钥: {key_name}...")
    payload = {"name": key_name, "ssh_key": pubkey}
    r = requests.post(f"{BASE}/ssh-keys", headers=HEADERS, json=payload)
    
    if r.status_code == 201:
        print(f"  ✅ 上传成功")
        return r.json()["ssh_key"]["id"]
    elif r.status_code == 400 and "already exists" in r.text:
        print(f"  ⚠️ 公钥已存在，正在查找现有 ID...")
        keys = requests.get(f"{BASE}/ssh-keys", headers=HEADERS).json()["ssh_keys"]
        for k in keys:
            if k["ssh_key"].strip() == pubkey.strip():
                print(f"  ✅ 找到现有 ID")
                return k["id"]
    
    print(f"❌ 公钥 {key_name} 配置失败: {r.status_code} - {r.text}")
    sys.exit(1)

def create_instance(ssh_key_ids):
    """接收一个包含多个 Key ID 的列表"""
    print("⏳ 正在通过模板创建实例...")
    payload = {
        "region": "atl",
        "template_id": TEMPLATE_ID,
        "backups": "disabled",
        "label": "termux-test",  # 统一标签，方便后续批量销毁
        "sshkey_id": ssh_key_ids # 这里传入 ID 列表
    }
    r = requests.post(f"{BASE}/instances", headers=HEADERS, json=payload)
    if r.status_code == 202:
        inst = r.json()["instance"]
        print(f"✅ 实例创建成功，ID: {inst['id']}")
        return inst["id"]
    else:
        print(f"❌ 创建失败: {r.status_code} - {r.text}")
        sys.exit(1)

def wait_for_active(instance_id):
    print("⏳ 等待实例启动", end="", flush=True)
    for _ in range(30):
        r = requests.get(f"{BASE}/instances/{instance_id}", headers=HEADERS)
        if r.status_code == 200:
            info = r.json()["instance"]
            if info["status"] == "active":
                print("\n🎉 实例已就绪！")
                return info["v6_main_ip"]
        print(".", end="", flush=True)
        time.sleep(10)
    print("\n❌ 实例启动超时。")
    return None
import subprocess
if __name__ == "__main__":
    # 1. 分别上传两把钥匙并获取 ID
    key_id_1 = upload_and_get_key_id(SSH_PUBKEY_1, "termux-key")
    key_id_2 = upload_and_get_key_id(SSH_PUBKEY_2, "windows-key")
    # 把两个 ID 组合成一个列表
    all_key_ids = [key_id_1, key_id_2]
    
    # 2. 带着两把钥匙去创建实例
    instance_id = create_instance(all_key_ids)
    
    # 3. 等待启动
    ipv6 = wait_for_active(instance_id)
    key_path = os.path.expanduser("~/.ssh/id_ed25519")
    if ipv6:
        print("\n" + "="*50)
        print(f"🌍 实例 IPv6: {ipv6}")
        print(f"📱 手机登录: ssh -i ~/.ssh/id_ed25519 root@{ipv6}")
        print(f"💻 电脑登录: ssh -i C:\\Users\\wo\\.ssh\\id_ed25519 root@{ipv6}")
        print(f"🆔 你的实例 ID: {instance_id}")
        print("="*50)
        time.sleep(10)
        os.execvp("ssh", ["ssh", "-i", key_path, f"root@{ipv6}"])
