import sqlite3
import requests
from pathlib import Path
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from typing import Optional

# ------------------ Config ------------------
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "survey_data.db"
DROPBOX_URL = "https://www.dropbox.com/scl/fi/9y1fwira5jpoip4lzh5a4/survey_data.db?rlkey=phr69jvzudrok1k0u2sdltwhd&st=bys086nx&dl=1"

# ------------------ Helpers ------------------
def download_from_dropbox(url: str, dest_path: str):
    """Download file from Dropbox shared link"""
    r = requests.get(url, stream=True)
    r.raise_for_status()
    with open(dest_path, "wb") as f:
        for chunk in r.iter_content(chunk_size=8192):
            f.write(chunk)
    print(f"✅ Downloaded DB from Dropbox → {dest_path}")

def validate_sqlite(db_path: str):
    """Validate SQLite DB and rebuild if corrupted"""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("PRAGMA integrity_check;")
        result = cursor.fetchone()
        conn.close()
        if result[0] != "ok":
            raise sqlite3.DatabaseError("Corrupted DB")
    except Exception as e:
        print(f"⚠️ Database error: {e}. Attempting auto-repair...")
        repair_sqlite(db_path)

def repair_sqlite(db_path: str):
    """Try to repair corrupted SQLite DB by dumping"""
    new_db = db_path.with_name("survey_data_repaired.db")
    try:
        old_conn = sqlite3.connect(db_path)
        new_conn = sqlite3.connect(new_db)

        with new_conn:
            for line in old_conn.iterdump():
                if line not in ("BEGIN;", "COMMIT;"):
                    try:
                        new_conn.execute(line)
                    except Exception:
                        continue  # skip bad rows

        old_conn.close()
        new_conn.close()

        db_path.unlink(missing_ok=True)
        new_db.rename(db_path)
        print("✅ Database repaired successfully!")
    except Exception as e:
        print(f"❌ Repair failed: {e}")

# ------------------ Initialize DB ------------------
if not DB_PATH.exists():
    print("⚠️ survey_data.db not found, downloading...")
    download_from_dropbox(DROPBOX_URL, str(DB_PATH))

validate_sqlite(str(DB_PATH))

# ------------------ FastAPI ------------------
app = FastAPI(title="Unified API Gateway")

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_connection():
    return sqlite3.connect(DB_PATH)

# ------------------ Routes ------------------
@app.get("/", response_class=HTMLResponse)
def home():
    return """
    <h2>✅ Unified API Gateway is Running</h2>
    <p>Try the endpoints:</p>
    <ul>
        <li><a href="/docs">/docs</a> → Swagger UI</li>
        <li><a href="/redoc">/redoc</a> → ReDoc docs</li>
        <li><a href="/api/HHFV_2019-20/metadata">/api/HHFV_2019-20/metadata</a></li>
        <li><a href="/api/HHFV_2019-20/data?limit=10">/api/HHFV_2019-20/data?limit=10</a></li>
    </ul>
    """

@app.get("/api/{table_name}/metadata")
def get_table_metadata(table_name: str):
    """Return column metadata for a given table"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(f"PRAGMA table_info({table_name})")
    cols = cursor.fetchall()
    conn.close()
    return [{"cid": c[0], "name": c[1], "type": c[2]} for c in cols]

@app.get("/api/{table_name}/data")
def get_table_data(
    table_name: str,
    limit: int = 100,
    offset: int = 0,
    filters: Optional[str] = Query(None, description="SQL WHERE clause, e.g., age>30 AND gender='M'")
):
    """Fetch table data with optional filters, limit, offset"""
    conn = get_connection()
    cursor = conn.cursor()

    query = f"SELECT * FROM {table_name}"
    if filters:
        query += f" WHERE {filters}"
    query += f" LIMIT {limit} OFFSET {offset}"

    try:
        cursor.execute(query)
        rows = cursor.fetchall()
        col_names = [desc[0] for desc in cursor.description]
        conn.close()
        return {"columns": col_names, "rows": rows}
    except Exception as e:
        conn.close()
        return {"error": str(e)}
