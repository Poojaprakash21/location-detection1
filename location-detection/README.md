# 📍 Hybrid Location Detection Demo - Production Grade

A **production-grade** location detection system demonstrating how professional platforms (Google Maps, Uber, Swiggy) detect user location using a deterministic **hybrid fallback chain** with server-side traceability and proximity verification.

## 🎯 What This Demonstrates

This project implements a strictly ordered location detection flow:

1.  **GPS First** (Highest Accuracy)
    *   Direct OS-level location via browser Geolocation API.
    *   Automatic reverse geocoding to city/region level.
    *   **Chain Stop**: If GPS succeeds, the detection chain terminates immediately.
2.  **IP Geolocation** (Network Fallback)
    *   Multi-provider lookup (ipinfo.io, ipapi.co, ip-api.com).
    *   **Proximity Rule**: Auto-accepted only if within **20km** of the last known valid cache.
    *   Otherwise, triggers a manual confirmation prompt.
3.  **Cached Location** (Recovery)
    *   Retrieves the latest valid entry from SQLite (expires after 24 hours).
    *   Used as a fallback if IP lookup fails.
4.  **Manual Input** (Safety Net)
    *   Final fallback allows users to manually specify their location.

## 🆕 Advanced Features

*   ✅ **Traceability v1.0**: Every detection generates a detailed JSON trace (`backend/detection_trace.json`) for auditing decisions.
*   ✅ **20km Distance Rule**: Algorithmic verification of IP locations against historical cache to prevent spoofing or extreme inaccuracies.
*   ✅ **Debug Trace UI**: Toggleable real-time timeline in the frontend to visualize the backend's decision logic.
*   ✅ **Safety Locking**: Frontend prevents automatic retry loops once a location is verified.

## 🏗️ Project Structure

```text
location-demo/
├── backend/
│   ├── main.py                 # FastAPI application & Hybrid logic
│   ├── requirements.txt        # Python dependencies
│   ├── location_cache.db       # SQLite persistent storage
│   ├── detection_trace.json    # Audit log of the latest detection
│   └── location_output.json    # Standardized output log
├── frontend/
│   └── index.html              # Vanilla JS application with Debug UI
└── README.md                   # This file
```

## 🚀 How to Run the Project

You do not need any batch files to run this project. Follow these cross-platform steps:

### 1. Start the Backend

1.  Navigate to the backend directory:
    ```bash
    cd backend
    ```
2.  (Optional) Create and activate a virtual environment:
    ```bash
    python -m venv venv
    # Windows:
    .\venv\Scripts\activate
    # macOS/Linux:
    source venv/bin/activate
    ```
3.  Install requirements:
    ```bash
    pip install -r requirements.txt
    ```
4.  Run the server:
    ```bash
    python -m uvicorn main:app --host 0.0.0.0 --port 8000
    ```
    The API will be available at `http://localhost:8000`.

### 2. Start the Frontend

1.  Open a new terminal and navigate to the root directory.
2.  Start a simple HTTP server:
    ```bash
    python -m http.server 8080
    ```
3.  Open your browser and navigate to:
    `http://localhost:8080/frontend/index.html`

## 📡 Traceability & Audit Logs

For every detection attempt, the backend produces a trace that explains **why** a certain source was chosen.

**Example Trace Output:**
```json
{
  "trace_version": "v1.0",
  "gps_attempted": true,
  "gps_success": false,
  "ip_attempted": true,
  "ip_provider_used": "ipinfo.io",
  "cache_found": true,
  "distance_km": 1.25,
  "decision": "IP accepted (matches cache)",
  "final_source": "ip",
  "timestamp": "2026-02-17T13:00:00"
}
```

You can view this trace visually by clicking **"Show Trace ▸"** in the application UI.

## 🔒 Privacy & Best Practices

*   **Transparent Permissions**: Users are explicitly prompted for GPS access.
*   **No Background Tracking**: Location is only updated upon manual trigger or fresh session load.
*   **Encapsulated Logic**: All verification logic happens on the server to prevent client-side manipulation.
