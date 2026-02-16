"""
Hybrid Location Detection Backend - Production Grade
Implements GPS → Cache → IP → Manual fallback chain
"""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
import httpx
import json
import sqlite3
from datetime import datetime, timedelta
import os
from contextlib import contextmanager

app = FastAPI(title="Hybrid Location Detection API")

# Enable CORS for local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify exact origins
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

# Database configuration
DB_PATH = os.path.join(os.path.dirname(__file__), "location_cache.db")
CACHE_EXPIRY_HOURS = 24

def is_valid_gps_data(latitude: Optional[float], longitude: Optional[float]) -> bool:
    """
    Validate GPS coordinates.
    Returns False if:
    - Either coordinate is None
    - Both coordinates are exactly 0.0 (common invalid/denied GPS signal)
    - Coordinates are out of valid range
    
    (0,0) is technically valid (Gulf of Guinea) but is commonly sent by
    browsers/clients when GPS is denied or unavailable, so we treat it as invalid.
    """
    if latitude is None or longitude is None:
        return False
    
    # Reject (0,0) as invalid GPS data
    if latitude == 0.0 and longitude == 0.0:
        return False
    
    # Validate coordinate ranges
    if not (-90 <= latitude <= 90):
        return False
    if not (-180 <= longitude <= 180):
        return False
    
    return True

@contextmanager
def get_db():
    """Context manager for database connections"""
    # Increase timeout to reduce "database is locked" errors
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()

def init_database():
    """Initialize SQLite database for location caching"""
    with get_db() as conn:
        # Enable Write-Ahead Logging (WAL) for better concurrency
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
    """Save location data to SQLite database"""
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

def get_cached_location() -> Optional[dict]:
    """Retrieve last known location if within cache expiry period"""
    try:
        with get_db() as conn:
            cursor = conn.execute("""
                SELECT * FROM location_cache 
                WHERE source IN ('gps', 'ip')
                ORDER BY created_at DESC 
                LIMIT 1
            """)
            row = cursor.fetchone()
            
            if row:
                # Check if cache is still valid (within 24 hours)
                created_at = datetime.fromisoformat(row["created_at"])
                if datetime.now() - created_at < timedelta(hours=CACHE_EXPIRY_HOURS):
                    return {
                        "latitude": row["latitude"],
                        "longitude": row["longitude"],
                        "accuracy": row["accuracy"],
                        "city": row["city"],
                        "area": row["area"],
                        "region": row["region"],
                        "source": "cached",
                        "timestamp": row["timestamp"],
                        "cached": True
                    }
            return None
    except Exception as e:
        print(f"Error retrieving cached location: {e}")
        return None

def get_current_timestamp() -> str:
    """Get current timestamp in ISO-8601 format"""
    return datetime.now().isoformat()

async def reverse_geocode(latitude: float, longitude: float) -> dict:
    """
    Perform reverse geocoding using OpenStreetMap Nominatim
    Converts coordinates to human-readable address
    """
    try:
        async with httpx.AsyncClient() as client:
            url = "https://nominatim.openstreetmap.org/reverse"
            params = {
                "lat": latitude,
                "lon": longitude,
                "format": "json",
                "addressdetails": 1
            }
            headers = {
                "User-Agent": "HybridLocationDemo/2.0"  # Required by Nominatim
            }
            
            response = await client.get(url, params=params, headers=headers, timeout=10.0)
            
            if response.status_code == 200:
                data = response.json()
                address = data.get("address", {})
                
                # Extract location components
                city = (
                    address.get("city") or 
                    address.get("town") or 
                    address.get("village") or
                    address.get("municipality") or
                    "Unknown"
                )
                
                area = (
                    address.get("suburb") or
                    address.get("neighbourhood") or
                    address.get("quarter") or
                    None
                )
                
                region = (
                    address.get("state") or
                    address.get("province") or
                    address.get("region") or
                    None
                )
                
                return {
                    "city": city,
                    "area": area,
                    "region": region
                }
            else:
                return {"city": "Unknown", "area": None, "region": None}
                
    except Exception as e:
        print(f"Reverse geocoding error: {e}")
        return {"city": "Unknown", "area": None, "region": None}

async def get_ip_location(ip_address: str) -> dict:
    """
    Get location from IP address using ipapi.co
    Free tier: 1,000 requests/day, no API key required
    """
    try:
        async with httpx.AsyncClient() as client:
            # Use ipapi.co for IP geolocation
            url = f"https://ipapi.co/{ip_address}/json/"
            
            response = await client.get(url, timeout=10.0)
            
            if response.status_code == 200:
                data = response.json()
                
                return {
                    "latitude": data.get("latitude"),
                    "longitude": data.get("longitude"),
                    "city": data.get("city", "Unknown"),
                    "region": data.get("region"),
                    "country": data.get("country_name")
                }
            else:
                return None
                
    except Exception as e:
        print(f"IP geolocation error: {e}")
        return None

@app.on_event("startup")
async def startup_event():
    """Initialize database on startup"""
    init_database()
    print("✓ Database initialized")

@app.get("/")
async def root():
    """Health check endpoint"""
    return {
        "status": "online",
        "service": "Hybrid Location Detection API v2.0",
        "endpoints": [
            "/api/location/detect",
            "/api/location/gps",
            "/api/location/ip",
            "/api/location/manual"
        ]
    }

@app.post("/api/location/detect", response_model=LocationResponse)
async def detect_location_unified(request: Request, gps_data: Optional[GPSLocation] = None, gps_fail: bool = False):
    """
    Unified endpoint that implements the complete fallback chain:
    1. GPS (if provided)
    2. Cached location (ONLY IF gps_fail=True)
    3. IP-based geolocation (ONLY IF gps_fail=True)
    4. Returns null city for manual input prompt
    """
    # Step 1: Try GPS if provided AND valid
    if gps_data and is_valid_gps_data(gps_data.latitude, gps_data.longitude):
        geocoded = await reverse_geocode(gps_data.latitude, gps_data.longitude)
        
        location_data = {
            "latitude": gps_data.latitude,
            "longitude": gps_data.longitude,
            "accuracy": gps_data.accuracy,
            "city": geocoded["city"],
            "area": geocoded["area"],
            "region": geocoded["region"],
            "source": "gps",
            "timestamp": get_current_timestamp(),
            "cached": False
        }
        
        save_location_to_db(location_data)
        return LocationResponse(**location_data)
    
    # CRITICAL: Only proceed to Cache/IP if GPS explicit failure is flagged
    if not gps_fail:
        # If we are here, it means no GPS data provided, AND no failure flag.
        # This implies the frontend hasn't even tried GPS yet.
        # Return a "pending" or "unknown" state so frontend doesn't show Cache.
        return LocationResponse(
            latitude=None,
            longitude=None,
            accuracy=None,
            city=None,
            area=None,
            region=None,
            source="pending_gps", # Signal to frontend: Wait for GPS
            timestamp=get_current_timestamp(),
            cached=False
        )

    # Step 2: Try cached location (ONLY if GPS failed)
    cached = get_cached_location()
    if cached:
        return LocationResponse(**cached)
    
    # Step 3: Try IP-based geolocation
    client_ip = request.client.host
    
    # For local testing, use auto-detect
    if client_ip in ["127.0.0.1", "localhost", "::1"]:
        client_ip = "json"  # ipapi.co auto-detect endpoint
    
    ip_data = await get_ip_location(client_ip)
    
    if ip_data and ip_data["city"] != "Unknown":
        location_data = {
            "latitude": ip_data.get("latitude"),
            "longitude": ip_data.get("longitude"),
            "accuracy": None,
            "city": ip_data["city"],
            "area": None,
            "region": ip_data.get("region"),
            "source": "ip",
            "timestamp": get_current_timestamp(),
            "cached": False
        }
        
        save_location_to_db(location_data)
        return LocationResponse(**location_data)
    
    # Step 4: Return empty response to trigger manual input
    return LocationResponse(
        latitude=None,
        longitude=None,
        accuracy=None,
        city=None,
        area=None,
        region=None,
        source="unknown",
        timestamp=get_current_timestamp(),
        cached=False
    )

@app.post("/api/location/gps", response_model=LocationResponse)
async def detect_location_gps(location: GPSLocation):
    """
    Process GPS coordinates and perform reverse geocoding
    Used when user grants location permission
    
    Returns error response if GPS data is invalid (including 0,0)
    """
    # Validate GPS data
    if not is_valid_gps_data(location.latitude, location.longitude):
        return LocationResponse(
            latitude=None,
            longitude=None,
            accuracy=None,
            city=None,
            area=None,
            region=None,
            source="unknown",
            timestamp=get_current_timestamp(),
            cached=False
        )
    
    # Perform reverse geocoding
    geocoded = await reverse_geocode(location.latitude, location.longitude)
    
    # Build response
    location_data = {
        "latitude": location.latitude,
        "longitude": location.longitude,
        "accuracy": location.accuracy,
        "city": geocoded["city"],
        "area": geocoded["area"],
        "region": geocoded["region"],
        "source": "gps",
        "timestamp": get_current_timestamp(),
        "cached": False
    }
    
    # Save to database
    save_location_to_db(location_data)
    
    return LocationResponse(**location_data)

@app.post("/api/location/ip", response_model=LocationResponse)
async def detect_location_ip(request: Request):
    """
    Fallback to IP-based geolocation
    Used when GPS is denied or unavailable
    """
    # Get client IP address
    client_ip = request.client.host
    
    # For local testing, use a public IP (or let ipapi.co auto-detect)
    if client_ip in ["127.0.0.1", "localhost", "::1"]:
        client_ip = "json"  # Special endpoint that auto-detects
    
    # Get location from IP
    ip_data = await get_ip_location(client_ip)
    
    if ip_data:
        location_data = {
            "latitude": ip_data.get("latitude"),
            "longitude": ip_data.get("longitude"),
            "accuracy": None,
            "city": ip_data["city"],
            "area": None,
            "region": ip_data.get("region"),
            "source": "ip",
            "timestamp": get_current_timestamp(),
            "cached": False
        }
    else:
        # Fallback if IP detection fails
        location_data = {
            "latitude": None,
            "longitude": None,
            "accuracy": None,
            "city": "Unknown",
            "area": None,
            "region": None,
            "source": "ip",
            "timestamp": get_current_timestamp(),
            "cached": False
        }
    
    # Save to database
    save_location_to_db(location_data)
    
    return LocationResponse(**location_data)

@app.post("/api/location/manual", response_model=LocationResponse)
async def detect_location_manual(location: ManualLocation):
    """
    Accept manually entered location
    Final fallback when both GPS and IP fail
    """
    location_data = {
        "latitude": None,
        "longitude": None,
        "accuracy": None,
        "city": location.city,
        "area": None,
        "region": location.region,
        "source": "manual",
        "timestamp": get_current_timestamp(),
        "cached": False
    }
    
    # Save to database
    save_location_to_db(location_data)
    
    return LocationResponse(**location_data)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
