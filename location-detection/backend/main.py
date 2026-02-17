"""
Hybrid Location Detection Backend - Production Grade
Implements GPS → IP → Cache → Manual fallback chain with 20km Verification Logic
"""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, Dict, Any, List
import httpx
import json
import sqlite3
import math
from datetime import datetime, timedelta
import os
from contextlib import contextmanager

app = FastAPI(title="Hybrid Location Detection API")

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Pydantic models for request/response
class GPSLocation(BaseModel):
    latitude: float
    longitude: float
    accuracy: float

class ManualLocation(BaseModel):
    city: str
    region: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None

class TraceData(BaseModel):
    trace_version: str = "v1.0"
    gps_attempted: bool = False
    gps_success: bool = False
    ip_attempted: bool = False
    ip_provider_used: Optional[str] = None
    ip_raw_response: Optional[dict] = None
    cache_found: bool = False
    cache_coordinates: Optional[dict] = None
    distance_km: Optional[float] = None
    decision: str = ""
    final_source: str = ""
    chain_stopped: Optional[str] = None
    timestamp: str = ""

class LocationResponse(BaseModel):
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    accuracy: Optional[float] = None
    city: Optional[str] = None
    area: Optional[str] = None
    region: Optional[str] = None
    source: str
    timestamp: str
    cached: bool = False
    verified: bool = False
    requires_confirmation: bool = False
    trace: Optional[TraceData] = None

# Constants
DB_PATH = os.path.join(os.path.dirname(__file__), "location_cache.db")
CACHE_EXPIRY_HOURS = 24
DISTANCE_THRESHOLD_KM = 20.0
TRACE_PATH = os.path.join(os.path.dirname(__file__), "detection_trace.json")

def calculate_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate distance between two points using Haversine formula"""
    R = 6371.0 # Earth radius in km
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

def is_valid_gps_data(latitude: Optional[float], longitude: Optional[float]) -> bool:
    if latitude is None or longitude is None or (latitude == 0.0 and longitude == 0.0):
        return False
    return -90 <= latitude <= 90 and -180 <= longitude <= 180

@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()

def init_database():
    with get_db() as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS location_cache (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                latitude REAL,
                longitude REAL,
                accuracy REAL,
                city TEXT,
                area TEXT,
                region TEXT,
                source TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()

def save_location_to_db(location_data: dict):
    try:
        with get_db() as conn:
            conn.execute("""
                INSERT INTO location_cache 
                (latitude, longitude, accuracy, city, area, region, source, timestamp, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                location_data.get("latitude"),
                location_data.get("longitude"),
                location_data.get("accuracy"),
                location_data.get("city"),
                location_data.get("area"),
                location_data.get("region"),
                location_data["source"],
                location_data["timestamp"],
                datetime.now().isoformat()
            ))
            conn.commit()
    except Exception as e:
        print(f"Error saving to database: {e}")

def save_trace_file(trace: dict):
    try:
        with open(TRACE_PATH, "w") as f:
            json.dump(trace, f, indent=2)
    except Exception as e:
        print(f"Error saving trace file: {e}")

def get_latest_valid_cache() -> Optional[dict]:
    """Retrieve last known valid location if within 24 hours"""
    try:
        with get_db() as conn:
            cursor = conn.execute("""
                SELECT * FROM location_cache 
                WHERE source IN ('gps', 'ip', 'manual')
                ORDER BY created_at DESC 
                LIMIT 1
            """)
            row = cursor.fetchone()
            if row:
                created_at = datetime.fromisoformat(row["created_at"])
                if datetime.now() - created_at < timedelta(hours=CACHE_EXPIRY_HOURS):
                    return dict(row)
            return None
    except Exception as e:
        print(f"Error retrieving cache: {e}")
        return None

def get_current_timestamp() -> str:
    return datetime.now().isoformat()

async def reverse_geocode(latitude: float, longitude: float) -> dict:
    try:
        async with httpx.AsyncClient() as client:
            url = "https://nominatim.openstreetmap.org/reverse"
            params = {"lat": latitude, "lon": longitude, "format": "json", "addressdetails": 1}
            headers = {"User-Agent": "HybridLocationDemo/2.0"}
            response = await client.get(url, params=params, headers=headers, timeout=10.0)
            if response.status_code == 200:
                data = response.json()
                address = data.get("address", {})
                city = address.get("city") or address.get("town") or address.get("village") or address.get("municipality") or "Unknown"
                area = address.get("suburb") or address.get("neighbourhood") or address.get("quarter") or None
                region = address.get("state") or address.get("province") or address.get("region") or None
                return {"city": city, "area": area, "region": region}
            return {"city": "Unknown", "area": None, "region": None}
    except Exception as e:
        print(f"Reverse geocoding error: {e}")
        return {"city": "Unknown", "area": None, "region": None}

async def get_ip_location_multi(ip: str, trace_dict: dict) -> Optional[Dict]:
    providers = [
        {
            "name": "ipinfo.io",
            "url": f"https://ipinfo.io/{ip}/json" if ip != "json" else "https://ipinfo.io/json",
            "handler": lambda d: {
                "latitude": float(d.get("loc", "0,0").split(",")[0]) if "loc" in d else None,
                "longitude": float(d.get("loc", "0,0").split(",")[1]) if "loc" in d else None,
                "city": d.get("city"),
                "region": d.get("region")
            }
        },
        {
            "name": "ipapi.co",
            "url": f"https://ipapi.co/{ip}/json/" if ip != "json" else "https://ipapi.co/json/",
            "handler": lambda d: {
                "latitude": d.get("latitude"),
                "longitude": d.get("longitude"),
                "city": d.get("city"),
                "region": d.get("region")
            }
        },
        {
            "name": "ip-api.com",
            "url": f"http://ip-api.com/json/{ip}" if ip != "json" else "http://ip-api.com/json/",
            "handler": lambda d: {
                "latitude": d.get("lat"),
                "longitude": d.get("lon"),
                "city": d.get("city"),
                "region": d.get("regionName")
            }
        }
    ]

    async with httpx.AsyncClient() as client:
        for provider in providers:
            print(f"Trying {provider['name']}...")
            try:
                response = await client.get(provider["url"], timeout=5.0)
                if response.status_code == 200:
                    raw_data = response.json()
                    print(f"IP RAW RESPONSE FROM {provider['name']}: {raw_data}")
                    trace_dict["ip_raw_response"] = raw_data
                    trace_dict["ip_provider_used"] = provider["name"]
                    norm = provider["handler"](raw_data)
                    if norm.get("latitude") and norm.get("longitude") and norm.get("city") and norm["city"] != "Unknown":
                        return norm
            except Exception as e:
                print(f"Error calling {provider['name']}: {e}")
    return None

@app.on_event("startup")
async def startup_event():
    init_database()
    print("✓ Database initialized")

@app.get("/")
async def root():
    return {"status": "online", "service": "Hybrid Location Detection API v3.0"}

@app.post("/api/location/gps", response_model=LocationResponse)
async def detect_location_gps(gps_data: GPSLocation):
    trace = TraceData(gps_attempted=True, timestamp=get_current_timestamp()).dict()
    if is_valid_gps_data(gps_data.latitude, gps_data.longitude):
        geocoded = await reverse_geocode(gps_data.latitude, gps_data.longitude)
        location_data = {
            "latitude": gps_data.latitude, "longitude": gps_data.longitude, "accuracy": gps_data.accuracy,
            "city": geocoded["city"], "area": geocoded["area"], "region": geocoded["region"],
            "source": "gps", "timestamp": get_current_timestamp(), "verified": True, "requires_confirmation": False
        }
        trace.update({"gps_success": True, "decision": "GPS accepted", "final_source": "gps", "chain_stopped": "gps"})
        save_location_to_db(location_data)
        save_trace_file(trace)
        return {**location_data, "trace": trace}
    
    trace.update({"gps_success": False, "decision": "GPS rejected", "final_source": "none"})
    save_trace_file(trace)
    return {"source": "none", "verified": False, "requires_confirmation": False, "timestamp": get_current_timestamp(), "trace": trace}

@app.post("/api/location/detect", response_model=LocationResponse)
async def detect_location_unified(request: Request, gps_data: Optional[GPSLocation] = None, gps_fail: bool = False):
    trace = TraceData(timestamp=get_current_timestamp()).dict()
    
    # 1. GPS
    if not gps_fail:
        trace["gps_attempted"] = True
        if gps_data and is_valid_gps_data(gps_data.latitude, gps_data.longitude):
            geocoded = await reverse_geocode(gps_data.latitude, gps_data.longitude)
            location_data = {
                "latitude": gps_data.latitude, "longitude": gps_data.longitude, "accuracy": gps_data.accuracy,
                "city": geocoded["city"], "area": geocoded["area"], "region": geocoded["region"],
                "source": "gps", "timestamp": get_current_timestamp(), "verified": True, "requires_confirmation": False
            }
            trace.update({"gps_success": True, "decision": "GPS accepted", "final_source": "gps", "chain_stopped": "gps"})
            save_location_to_db(location_data)
            save_trace_file(trace)
            return {**location_data, "trace": trace}
        
        trace["gps_success"] = False
        save_trace_file(trace)
        return {"source": "pending_gps", "timestamp": get_current_timestamp(), "verified": False, "requires_confirmation": False, "trace": trace}

    # 2. IP
    trace["ip_attempted"] = True
    client_ip = request.client.host
    if client_ip in ["127.0.0.1", "localhost", "::1"]: client_ip = "json"
    
    ip_data = await get_ip_location_multi(client_ip, trace)
    
    if ip_data:
        cache = get_latest_valid_cache()
        verified = False
        requires_confirmation = True
        decision = "IP accepted but no cache to verify"
        
        if cache:
            trace["cache_found"] = True
            trace["cache_coordinates"] = {"lat": cache["latitude"], "lon": cache["longitude"]}
            dist = calculate_distance_km(ip_data["latitude"], ip_data["longitude"], cache["latitude"], cache["longitude"])
            trace["distance_km"] = round(dist, 2)
            if dist < 20.0:
                decision = "IP accepted (matches cache)"
                verified = True
                requires_confirmation = False
                save_location_to_db({**ip_data, "accuracy": 5000, "source": "ip", "timestamp": get_current_timestamp()})
            else:
                decision = "IP differs from cache"
        
        trace.update({"decision": decision, "final_source": "ip"})
        save_trace_file(trace)
        return {
            "latitude": ip_data["latitude"], "longitude": ip_data["longitude"], "accuracy": 5000,
            "city": ip_data["city"], "region": ip_data.get("region"),
            "source": "ip", "timestamp": get_current_timestamp(),
            "verified": verified, "requires_confirmation": requires_confirmation, "trace": trace
        }

    # 3. Cache Fallback
    cache = get_latest_valid_cache()
    if cache:
        trace.update({"cache_found": True, "decision": "Cache used after IP failure", "final_source": "cache"})
        save_trace_file(trace)
        return {**cache, "source": "cache", "verified": True, "requires_confirmation": False, "trace": trace}
    
    # 4. Total Failure
    trace.update({"decision": "Manual required", "final_source": "none"})
    save_trace_file(trace)
    return {"source": "none", "verified": False, "requires_confirmation": False, "timestamp": get_current_timestamp(), "trace": trace}

@app.post("/api/location/manual", response_model=LocationResponse)
async def detect_location_manual(location: ManualLocation):
    trace = TraceData(decision="Manual input used", final_source="manual", timestamp=get_current_timestamp()).dict()
    location_data = {
        "latitude": location.latitude, "longitude": location.longitude, "accuracy": None,
        "city": location.city, "area": None, "region": location.region,
        "source": "manual", "timestamp": get_current_timestamp(), "cached": False,
        "verified": True, "requires_confirmation": False
    }
    save_location_to_db(location_data)
    save_trace_file(trace)
    return {**location_data, "trace": trace}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
