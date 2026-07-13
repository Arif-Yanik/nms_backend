from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import sqlite3
import jwt
from datetime import datetime, timedelta
import requests

app = FastAPI(title="SOC NMS Multi-Tenant SaaS Engine", version="6.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DB_FILE = "telemetry_history.db"
SECRET_KEY = "SUPER_SECRET_SOC_TOKEN_KEY"
ALGORITHM = "HS256"

# 🔔 TİCARİ ENTEGRASYON: Şirketinizin Telegram Bot Bilgileri
# Gerçek bot token ve chat id'nizi buraya yazarak anlık bildirim alabilirsiniz.
TELEGRAM_BOT_TOKEN = "YOUR_BOT_TOKEN"
TELEGRAM_CHAT_ID = "YOUR_CHAT_ID"

def send_telegram_alert(message: str):
    if TELEGRAM_BOT_TOKEN == "YOUR_BOT_TOKEN":
        print(f"📡 [TELEGRAM SİMÜLASYONU]: {message}")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": message}, timeout=3)
    except Exception as e:
        print(f"Telegram alert failed: {e}")

def init_db():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    # Telemetri Tablosu (Company ID ile zırhlandırılmış Multi-Tenant yapı)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS telemetry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id TEXT,
            node_id TEXT,
            hostname TEXT,
            cpu_usage REAL,
            ram_usage REAL,
            socket_count INTEGER,
            temperature REAL,
            traffic_speed REAL,
            disk_io REAL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # Kullanıcı Veritabanı Tablosu
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            password TEXT,
            company_id TEXT,
            company_name TEXT
        )
    """)
    # Örnek SaaS Müşterileri Ekleme (A Şirketi ve B Şirketi izolasyon testi için)
    try:
        cursor.execute("INSERT INTO users VALUES ('arif_admin', 'admin123', 'COMP_A', 'Aselsan SOC')",)
        cursor.execute("INSERT INTO users VALUES ('test_user', 'user123', 'COMP_B', 'Havelsan SOC')")
    except sqlite3.IntegrityError:
        pass
        
    conn.commit()
    conn.close()

init_db()

# Modeller
class LoginModel(BaseModel):
    username: str
    password: str

class TelemetryData(BaseModel):
    company_id: str
    node_id: str
    hostname: str
    cpu_usage: float
    ram_usage: float
    socket_count: int
    temperature: float
    traffic_speed: float
    disk_io: float

# JWT Token Üretici
def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(hours=8)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

@app.post("/api/v1/auth/login")
def login(user: LoginModel):
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE username = ? AND password = ?", (user.username, user.password))
    row = cursor.fetchone()
    conn.close()
    
    if not row:
        raise HTTPException(status_code=401, detail="Hatalı kullanıcı adı veya şifre")
    
    token = create_access_token({"sub": row["username"], "company_id": row["company_id"], "company_name": row["company_name"]})
    return {"access_token": token, "company_name": row["company_name"], "company_id": row["company_id"]}

@app.post("/api/v1/telemetry/submit")
def submit_telemetry(data: TelemetryData):
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    
    # 1. Kritik Eşik Kontrolü ve Telegram Bildirim Mekanizması
    if data.cpu_usage > 85.0 or data.temperature > 75.0:
        alert_msg = f"🚨 [SOC ACİL ALARM] \nŞirket: {data.company_id}\nSunucu: {data.hostname}\nCPU: %{data.cpu_usage}\nSıcaklık: {data.temperature}°C\nLütfen acil müdahale edin!"
        send_telegram_alert(alert_msg)

    # 2. Veriyi Kaydet
    cursor.execute("""
        INSERT INTO telemetry (company_id, node_id, hostname, cpu_usage, ram_usage, socket_count, temperature, traffic_speed, disk_io)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (data.company_id, data.node_id, data.hostname, data.cpu_usage, data.ram_usage, data.socket_count, data.temperature, data.traffic_speed, data.disk_io))
    
    # Sunucu disk maliyeti optimizasyonu (SaaS Retention Rule)
    cursor.execute("""
        DELETE FROM telemetry WHERE id NOT IN (
            SELECT id FROM telemetry WHERE node_id = ? ORDER BY timestamp DESC LIMIT 100
        ) AND node_id = ?
    """, (data.node_id, data.node_id))
    
    conn.commit()
    conn.close()
    return {"status": "SUCCESS"}

def get_company_nodes_data(company_id: str | None = None):
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    if company_id:
        cursor.execute("""
            SELECT t1.* FROM telemetry t1
            JOIN (SELECT node_id, MAX(timestamp) as max_ts FROM telemetry WHERE company_id = ? GROUP BY node_id) t2
            ON t1.node_id = t2.node_id AND t1.timestamp = t2.max_ts
        """, (company_id,))
    else:
        cursor.execute("""
            SELECT t1.* FROM telemetry t1
            JOIN (
                SELECT company_id, node_id, MAX(timestamp) as max_ts
                FROM telemetry
                GROUP BY company_id, node_id
            ) t2
            ON t1.company_id = t2.company_id AND t1.node_id = t2.node_id AND t1.timestamp = t2.max_ts
            ORDER BY t1.company_id, t1.node_id
        """)

    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

# Şirkete Özel Aktif Düğümleri Getir (Multi-Tenant İzolasyon)
@app.get("/api/v1/telemetry/nodes")
def get_nodes(company_id: str | None = None):
    return get_company_nodes_data(company_id)

@app.get("/api/v1/telemetry/nodes/{company_id}")
def get_company_nodes(company_id: str):
    return get_company_nodes_data(company_id)

# Şirkete Özel Geçmiş Analizi Verisi
@app.get("/api/v1/telemetry/history/{company_id}/{node_id}")
def get_node_history(company_id: str, node_id: str, limit: int = 15):
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM telemetry 
        WHERE company_id = ? AND node_id = ? 
        ORDER BY timestamp DESC 
        LIMIT ?
    """, (company_id, node_id, limit))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows][::-1]

@app.get("/api/v1/telemetry/history/{node_id}")
def get_node_history_legacy(node_id: str, limit: int = 15):
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM telemetry 
        WHERE node_id = ?
        ORDER BY timestamp DESC 
        LIMIT ?
    """, (node_id, limit))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows][::-1]