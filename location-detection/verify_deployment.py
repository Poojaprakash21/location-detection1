import requests
import sqlite3
import os
import sys

def check_frontend():
    try:
        response = requests.get("http://localhost:8080")
        if response.status_code == 200:
            print("✓ Frontend is running at http://localhost:8080")
            
            # Verify strict logic is present
            content = response.text
            if "gps_fail=true" in content and "resetUI()" in content:
                print("✓ Frontend strict logic verified")
                return True
            else:
                print("✗ Frontend running but missing strict logic updates")
                return False
        else:
            print(f"✗ Frontend returned status code {response.status_code}")
            return False
    except Exception as e:
        print(f"✗ Frontend check failed: {e}")
        return False

def check_database():
    db_path = os.path.join("backend", "location_cache.db")
    if not os.path.exists(db_path):
        print(f"✗ Database file not found at {db_path}")
        return False
        
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT count(*) FROM location_cache")
        count = cursor.fetchone()[0]
        print(f"✓ Database is active. Row count: {count}")
        conn.close()
        return True
    except Exception as e:
        print(f"✗ Database check failed: {e}")
        return False

if __name__ == "__main__":
    print("--- Deployment Verification ---")
    f_ok = check_frontend()
    d_ok = check_database()
    
    if f_ok and d_ok:
        print("--- ALL SYSTEMS GO ---")
        sys.exit(0)
    else:
        print("--- VERIFICATION FAILED ---")
        sys.exit(1)
