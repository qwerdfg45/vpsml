import requests

# ================= 配置区域 =================
API_KEY = ""
# ============================================

BASE = "https://api.vultr.com/v2"
HEADERS = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json"
}

def destroy_by_id(instance_id):
    print(f"🗑️ 正在销毁实例 {instance_id}...")
    r = requests.delete(f"{BASE}/instances/{instance_id}", headers=HEADERS)
    if r.status_code == 204:
        print("✅ 销毁成功！计费已停止。")
    else:
        print(f"❌ 销毁失败，状态码: {r.status_code} (请检查 ID 是否正确)")

def destroy_all():
    print("🔍 正在获取账号下所有实例...")
    r = requests.get(f"{BASE}/instances", headers=HEADERS)
    if r.status_code != 200:
        print(f"❌ 获取列表失败，请检查 API Key。状态码: {r.status_code}")
        return
    
    instances = r.json().get("instances", [])
    
    if not instances:
        print("✨ 当前账号下没有任何实例。")
        return
        
    print(f"⚠️ 找到 {len(instances)} 台实例，准备全部销毁...")
    
    # 留出 3 秒反悔时间
    import time
    time.sleep(3)
    
    for inst in instances:
        # 获取标签，方便打印时识别
        label = inst.get("label") or "无标签"
        print(f"-> 目标: {inst['id']} (标签: {label})")
        destroy_by_id(inst["id"])

if __name__ == "__main__":
    destroy_all()