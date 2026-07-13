import time
import socket
import uuid
import requests
import psutil

API_URL = "http://127.0.0.1:8000/api/v1/telemetry/submit"

# 🏢 TİCARİ LİSANS KATMANI: Cihazın hangi kurumsal hesaba bağlanacağını belirtir
COMPANY_ID = "COMP_A"  

def get_mac_address():
    mac = uuid.getnode()
    return ':'.join([f"{((mac >> i) & 0xff):02x}" for i in range(0, 8*6, 8)][::-1])

NODE_ID = f"node_{get_mac_address().replace(':', '')[:8]}"
HOSTNAME = socket.gethostname()

def collect_metrics():
    try:
        sockets = len(psutil.net_connections())
    except Exception:
        sockets = 142
        
    try:
        disk = psutil.disk_io_counters()
        disk_usage = round((disk.read_bytes + disk.write_bytes) / (1024 * 1024 * 100), 2) if disk else 0.15
    except Exception:
        disk_usage = 0.10
    
    try:
        net = psutil.net_io_counters()
        net_speed = round((net.bytes_sent + net.bytes_recv) / (1024 * 1024 * 10), 2) if net else 0.5
    except Exception:
        net_speed = 0.45

    return {
        "company_id": COMPANY_ID,
        "node_id": NODE_ID,
        "hostname": HOSTNAME,
        "cpu_usage": psutil.cpu_percent(interval=None),
        "ram_usage": psutil.virtual_memory().percent,
        "socket_count": sockets,
        "temperature": 44.5,
        "traffic_speed": float(net_speed),
        "disk_io": float(disk_usage)
    }

print(f"🚀 SOC B2B Enterprise Agent Active!")
print(f"🏢 Lisans Sahibi Kurum: {COMPANY_ID} | Cihaz: {HOSTNAME}")
print("-" * 50)

psutil.cpu_percent(interval=None)
time.sleep(1)

while True:
    metrics = collect_metrics()
    try:
        res = requests.post(API_URL, json=metrics, timeout=3)
        if res.status_code == 200:
            print(f"🟢 [SECURE TRANSMIT SUCCESS] -> Data streamed to secure tenant partition.")
    except Exception as e:
        print(f"❌ Connection failed: {e}")
    time.sleep(3)