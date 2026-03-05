from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from pydantic import BaseModel
from typing import List
import os
from pathlib import Path
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from fastapi.middleware.cors import CORSMiddleware
import pymysql
import whisper
import tempfile
import shutil
import re
import traceback

app = FastAPI(title="Voice Billing AI Service")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

def ensure_ffmpeg_path():
    ffmpeg_candidates = [
        Path(r"C:\Users\Admin\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.0.1-full_build\bin"),
        Path(r"C:\ffmpeg\bin"),
        Path(r"C:\Program Files\ffmpeg\bin"),
    ]
    current_path = os.environ.get("PATH", "")
    for candidate in ffmpeg_candidates:
        ffmpeg_exe = candidate / "ffmpeg.exe"
        if ffmpeg_exe.exists() and str(candidate) not in current_path:
            os.environ["PATH"] = f"{candidate};{current_path}"
            break

# === 1. Data Models ===
class InvoiceItem(BaseModel):
    id: int
    name: str
    price: float
    quantity: int
    unit: str
    gstRate: float
    amount: float
    cgst: float
    sgst: float

class VoiceResponse(BaseModel):
    items: List[InvoiceItem]
    applied_discount_percentage: float
    recommendations: List[str]
    message: str

# === 2. Database Connection Wrapper ===
# === 2. Database Connection Wrapper ===
def get_db_connection():
    return pymysql.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", "charmlive"),
        database=os.getenv("DB_NAME", "billing_crm"),
        cursorclass=pymysql.cursors.DictCursor
    )

def fetch_catalog():
    try:
        connection = get_db_connection()
        with connection.cursor() as cursor:
            cursor.execute("SHOW COLUMNS FROM product")
            cols = {row["Field"] for row in cursor.fetchall()}
            if "gst_percentage" in cols:
                gst_expr = "COALESCE(gst_percentage, 0)"
            elif "gst" in cols:
                gst_expr = "COALESCE(gst, 0)"
            else:
                gst_expr = "0"
            cursor.execute(
                f"SELECT id, name, base_price as price, {gst_expr} as gst_rate, category, unit FROM product"
            )
            result = cursor.fetchall()
            if not result:
                raise HTTPException(status_code=404, detail="No products found in database")
            return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    finally:
        if 'connection' in locals() and connection.open:
            connection.close()

def fetch_customer_history():
    try:
        connection = get_db_connection()
        with connection.cursor() as cursor:
            sql = """
            SELECT c.id as customer_id, c.name as customer_name, i_item.item_description as item_name, i_item.quantity, inv.issue_date
            FROM customer c
            JOIN invoice inv ON c.id = inv.customer_id
            JOIN invoice_item i_item ON inv.id = i_item.invoice_id
            ORDER BY inv.issue_date DESC
            """
            cursor.execute(sql)
            rows = cursor.fetchall()
            return rows if rows else []
    except Exception as e:
        print(f"Warning: Could not fetch customer history: {e}")
        return []
    finally:
        if 'connection' in locals() and connection.open:
            connection.close()

def get_customer_routines(customer_id: str):
    try:
        numeric_id = int(''.join(filter(str.isdigit, customer_id)))
        connection = get_db_connection()
        with connection.cursor() as cursor:
            sql = """
            SELECT i_item.item_description as name, MAX(inv.issue_date) as last_issue_date
            FROM invoice inv
            JOIN invoice_item i_item ON inv.id = i_item.invoice_id
            WHERE inv.customer_id = %s
            GROUP BY i_item.item_description
            ORDER BY last_issue_date DESC LIMIT 5
            """
            cursor.execute(sql, (numeric_id,))
            rows = cursor.fetchall()
            return [row['name'] for row in rows] if rows else []
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    finally:
        if 'connection' in locals() and connection.open:
            connection.close()

# === 3. RAG Setup (FAISS & Embeddings) ===
print("Initializing Embeddings...")
embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")

# Create FAISS Index for the Catalog dynamically
print("Loading Product Catalog...")
CATALOG = fetch_catalog()

# Deduplicate product catalog by name (keep latest/highest id)
catalog_by_name = {}
for item in CATALOG:
    key = item["name"].strip().lower()
    if key not in catalog_by_name or int(item.get("id", 0)) > int(catalog_by_name[key].get("id", 0)):
        catalog_by_name[key] = item
UNIQUE_CATALOG = list(catalog_by_name.values())

catalog_texts = [f"{item['name']} - {item.get('category', 'General')}" for item in UNIQUE_CATALOG]
catalog_metadatas = [
    {
        "id": item["id"],
        "name": item["name"],
        "price": float(item["price"]),
        "gst_rate": float(item.get("gst_rate") or 0.0),
        "category": item.get("category", "General"),
        "unit": item.get("unit", "pcs")
    }
    for item in UNIQUE_CATALOG
]
catalog_vectorstore = FAISS.from_texts(catalog_texts, embeddings, metadatas=catalog_metadatas)

# Create FAISS Index for Customer History (past purchases for similarity-based discounts)
print("Loading Customer Purchase History...")
CUSTOMER_HISTORY = fetch_customer_history()
if CUSTOMER_HISTORY:
    customer_texts = [
        f"Customer {row['customer_name']} bought {row['item_name']} quantity {row['quantity']} on {row['issue_date']}" 
        for row in CUSTOMER_HISTORY
    ]
    customer_metadatas = [
        {"customer_id": row["customer_id"], "customer_name": row["customer_name"], "item_name": row["item_name"], "quantity": row["quantity"], "date": str(row["issue_date"])} 
        for row in CUSTOMER_HISTORY
    ]
    customer_vectorstore = FAISS.from_texts(customer_texts, embeddings, metadatas=customer_metadatas)
else:
    print("Warning: No customer history found. Creating empty vectorstore.")
    customer_vectorstore = None

CATALOG_BY_NAME = {item["name"].strip().lower(): item for item in UNIQUE_CATALOG}

LANGUAGE_MAP = {
    "en-IN": "en",
    "ta-IN": "ta",
    "hi-IN": "hi"
}

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10
}
UNIT_ALIASES = {
    "kg": "kg", "kilo": "kg", "kilos": "kg",
    "l": "L", "liter": "L", "litre": "L", "liters": "L", "litres": "L",
    "packet": "packet", "packets": "packet",
    "piece": "piece", "pieces": "piece",
    "bottle": "bottle", "bottles": "bottle"
}

def parse_qty(raw: str):
    if not raw:
        return 1
    raw_l = raw.strip().lower()
    if raw_l.isdigit():
        return int(raw_l)
    return NUMBER_WORDS.get(raw_l, 1)

def normalize_text(txt: str):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", txt.lower())).strip()

def build_aliases(item_name: str):
    name_l = item_name.lower().strip()
    aliases = {name_l}
    for tok in name_l.split():
        if len(tok) >= 4:
            aliases.add(tok)
    if "oil" in name_l:
        aliases.add("oil")
    return sorted(aliases, key=len, reverse=True)

def extract_items_from_text(text: str):
    text_l = normalize_text(text)
    found = {}
    for product in UNIQUE_CATALOG:
        name = product["name"]
        aliases = build_aliases(name)
        matched_alias = None
        for alias in aliases:
            if re.search(rf"\b{re.escape(alias)}\b", text_l):
                matched_alias = alias
                break
        if not matched_alias:
            continue

        qty = 1
        unit = product.get("unit", "pcs")
        p1 = re.search(rf"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s*(kg|kilo|kilos|l|liter|litre|liters|litres|packet|packets|piece|pieces|bottle|bottles)?\s*(of\s+)?{re.escape(matched_alias)}\b", text_l)
        p2 = re.search(rf"\b{re.escape(matched_alias)}\s*(\d+|one|two|three|four|five|six|seven|eight|nine|ten)?\s*(kg|kilo|kilos|l|liter|litre|liters|litres|packet|packets|piece|pieces|bottle|bottles)?\b", text_l)
        m = p1 or p2
        if m:
            qty = parse_qty(m.group(1)) if m.group(1) else 1
            if len(m.groups()) > 1 and m.group(2):
                unit = UNIT_ALIASES.get(m.group(2).lower(), unit)

        key = name.lower()
        if key in found:
            found[key]["quantity"] += qty
        else:
            found[key] = {
                "name": name,
                "quantity": qty,
                "unit": unit
            }
    return list(found.values())

# Initialize Whisper model (this downloads the model on first run)
print("Loading Whisper model (this may take a minute...)")
try:
    ensure_ffmpeg_path()
    whisper_model = whisper.load_model(os.getenv("WHISPER_MODEL", "base"))
except Exception as e:
    print(f"Warning: Could not load Whisper. Falling back to mock transcription. {e}")
    whisper_model = None

# === 5. API Endpoints ===
@app.get("/health")
async def health_check():
    return {"status": "ok", "message": "Voice Billing AI Service is running"}

@app.post("/api/voice/process", response_model=VoiceResponse)
async def process_voice_command(
    audio: UploadFile = File(...), 
    language: str = Form("en-IN"),
    customer_id: str = Form("CUST123")
):
    try:
        # --- 0. Whisper Transcription ---
        text = ""
        if whisper_model:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".webm") as tmp:
                shutil.copyfileobj(audio.file, tmp)
                tmp_path = tmp.name
                
            try:
                whisper_lang = LANGUAGE_MAP.get(language)
                result = whisper_model.transcribe(tmp_path, language=whisper_lang)
                text = result["text"].strip()
            except Exception as transcribe_error:
                raise HTTPException(status_code=500, detail=f"Transcription failed: {str(transcribe_error)}")
            finally:
                os.remove(tmp_path)
        else:
            text = "Mocked transcribed text: add 2 kg apple"

        if not text:
            raise HTTPException(status_code=400, detail="Could not understand audio.")
             
        # --- 1. Similarity Search in Product Catalog ---
        docs = catalog_vectorstore.similarity_search(text, k=3)
        matched_catalog = [doc.metadata for doc in docs]
        
        # --- 2. Get customer routine items from DB ---
        routine_items = get_customer_routines(customer_id)
        
        # --- 3. Similarity search in customer history for discount ---
        discount = 0.0
        customer_similarities = []
        if customer_vectorstore:
            customer_docs = customer_vectorstore.similarity_search(f"Customer {customer_id} purchases", k=5)
            customer_similarities = [doc.metadata for doc in customer_docs]
            # Calculate discount based on similarity
            for sim in customer_similarities:
                if any(sim['item_name'].lower() in item['name'].lower() for item in matched_catalog):
                    discount = 5.0
                    break
        
        extracted_items = extract_items_from_text(text)
        if not extracted_items:
            raise HTTPException(status_code=400, detail=f"No product matched in catalog for: '{text}'")
        llm_data = {"items": extracted_items, "discount": discount, "recommendation": []}
            
        # Override discount with similarity-based calculation
        llm_data["discount"] = discount
            
        # --- 6. Build the final Invoice Items ---
        final_items = []
        for item_data in llm_data.get("items", []):
            item_name = item_data.get("name")
            qty = item_data.get("quantity", 1)
            unit = item_data.get("unit", "pcs")
            
            product = CATALOG_BY_NAME.get(item_name.lower().strip())
            if not product:
                continue
            price = float(product.get("price") or 0.0)
            gst_rate = float(product.get("gst_rate") or 0.0)
                 
            line_amount = price * qty
            tax_amount = line_amount * (gst_rate / 100)
            cgst = tax_amount / 2
            sgst = tax_amount / 2
            amount = line_amount + tax_amount
            
            final_items.append(InvoiceItem(
                id=len(final_items) + 100,
                name=item_name,
                price=price,
                quantity=int(qty),
                unit=unit,
                gstRate=gst_rate,
                amount=amount,
                cgst=cgst,
                sgst=sgst
            ))
            
        return VoiceResponse(
            items=final_items,
            applied_discount_percentage=llm_data.get("discount", 0.0),
            recommendations=llm_data.get("recommendation", []),
            message=f"Transcribed: '{text}' | Customer History Similarity Discount Applied: {discount}%"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
