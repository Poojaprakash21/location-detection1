"""
Comprehensive Test Suite for Hybrid Location Detection System
Tests all critical scenarios including GPS validation, fallback chain, and edge cases
"""

import requests
import json
import time
from datetime import datetime

# Configuration
BASE_URL = "http://localhost:8000"
COLORS = {
    "GREEN": "\033[92m",
    "RED": "\033[91m",
    "YELLOW": "\033[93m",
    "BLUE": "\033[94m",
    "RESET": "\033[0m"
}

def print_test(test_name):
    print(f"\n{COLORS['BLUE']}{'='*60}{COLORS['RESET']}")
    print(f"{COLORS['BLUE']}TEST: {test_name}{COLORS['RESET']}")
    print(f"{COLORS['BLUE']}{'='*60}{COLORS['RESET']}")

def print_pass(message):
    print(f"{COLORS['GREEN']}✓ PASS: {message}{COLORS['RESET']}")

def print_fail(message):
    print(f"{COLORS['RED']}✗ FAIL: {message}{COLORS['RESET']}")

def print_info(message):
    print(f"{COLORS['YELLOW']}ℹ INFO: {message}{COLORS['RESET']}")

# Test Results Tracker
test_results = {
    "passed": 0,
    "failed": 0,
    "tests": []
}

def record_test(test_name, passed, details=""):
    test_results["tests"].append({
        "name": test_name,
        "passed": passed,
        "details": details
    })
    if passed:
        test_results["passed"] += 1
    else:
        test_results["failed"] += 1

def test_health_check():
    """Test 0: Health check endpoint"""
    print_test("Health Check")
    try:
        response = requests.get(f"{BASE_URL}/")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "online"
        assert "Hybrid Location Detection API" in data["service"]
        print_pass("Backend is online and responding")
        print_info(f"Service: {data['service']}")
        record_test("Health Check", True)
        return True
    except Exception as e:
        print_fail(f"Health check failed: {e}")
        record_test("Health Check", False, str(e))
        return False

def test_valid_gps_input():
    """TEST 1: Valid GPS coordinates"""
    print_test("Valid GPS Input (Bangalore, India)")
    try:
        payload = {
            "latitude": 12.9716,
            "longitude": 77.5946,
            "accuracy": 18
        }
        response = requests.post(f"{BASE_URL}/api/location/gps", json=payload)
        assert response.status_code == 200
        data = response.json()
        
        # Verify response structure
        assert data["source"] == "gps", f"Expected source 'gps', got '{data['source']}'"
        assert data["latitude"] == 12.9716
        assert data["longitude"] == 77.5946
        assert data["accuracy"] == 18
        assert data["cached"] == False
        assert data["city"] is not None, "City should not be None"
        
        print_pass("Valid GPS coordinates accepted")
        print_info(f"Location: {data['city']}, {data['region']}")
        print_info(f"Source: {data['source']}")
        print_info(f"Coordinates: ({data['latitude']}, {data['longitude']})")
        record_test("Valid GPS Input", True)
        return True
    except AssertionError as e:
        print_fail(f"Assertion failed: {e}")
        record_test("Valid GPS Input", False, str(e))
        return False
    except Exception as e:
        print_fail(f"Test failed: {e}")
        record_test("Valid GPS Input", False, str(e))
        return False

def test_invalid_gps_zero_zero():
    """TEST 5: Invalid GPS input (0,0) - CRITICAL TEST"""
    print_test("Invalid GPS Input (0,0) - Must Reject")
    try:
        payload = {
            "latitude": 0.0,
            "longitude": 0.0,
            "accuracy": 10
        }
        response = requests.post(f"{BASE_URL}/api/location/gps", json=payload)
        assert response.status_code == 200
        data = response.json()
        
        # CRITICAL: (0,0) must be rejected and return unknown source
        assert data["source"] == "unknown", f"Expected source 'unknown' for (0,0), got '{data['source']}'"
        assert data["latitude"] is None, "Latitude should be None for invalid GPS"
        assert data["longitude"] is None, "Longitude should be None for invalid GPS"
        assert data["city"] is None, "City should be None for invalid GPS"
        
        print_pass("(0,0) coordinates correctly rejected")
        print_info(f"Source: {data['source']} (correct)")
        print_info("Fallback chain will be triggered")
        record_test("Invalid GPS (0,0) Rejection", True)
        return True
    except AssertionError as e:
        print_fail(f"CRITICAL BUG: {e}")
        print_fail("(0,0) coordinates were NOT rejected!")
        record_test("Invalid GPS (0,0) Rejection", False, str(e))
        return False
    except Exception as e:
        print_fail(f"Test failed: {e}")
        record_test("Invalid GPS (0,0) Rejection", False, str(e))
        return False

def test_unified_endpoint_with_valid_gps():
    """TEST 1b: Unified endpoint with valid GPS"""
    print_test("Unified Endpoint - Valid GPS")
    try:
        payload = {
            "latitude": 40.7128,
            "longitude": -74.0060,
            "accuracy": 25
        }
        response = requests.post(f"{BASE_URL}/api/location/detect", json=payload)
        assert response.status_code == 200
        data = response.json()
        
        assert data["source"] == "gps"
        assert data["latitude"] == 40.7128
        assert data["longitude"] == -74.0060
        assert data["cached"] == False
        
        print_pass("Unified endpoint accepts valid GPS")
        print_info(f"Location: {data['city']}, {data['region']}")
        record_test("Unified Endpoint - Valid GPS", True)
        return True
    except Exception as e:
        print_fail(f"Test failed: {e}")
        record_test("Unified Endpoint - Valid GPS", False, str(e))
        return False

def test_unified_endpoint_with_invalid_gps():
    """TEST 2: Unified endpoint with invalid GPS (0,0) - should fallback"""
    print_test("Unified Endpoint - Invalid GPS (0,0) Fallback")
    try:
        payload = {
            "latitude": 0.0,
            "longitude": 0.0,
            "accuracy": 10
        }
        response = requests.post(f"{BASE_URL}/api/location/detect", json=payload)
        assert response.status_code == 200
        data = response.json()
        
        # Should NOT be GPS source (must fallback to cache or IP)
        assert data["source"] != "gps", f"Should not use GPS source for (0,0), got '{data['source']}'"
        assert data["source"] in ["cached", "ip", "unknown"], f"Expected fallback source, got '{data['source']}'"
        
        print_pass("(0,0) coordinates triggered fallback chain")
        print_info(f"Fallback source: {data['source']}")
        if data["city"]:
            print_info(f"Fallback location: {data['city']}")
        record_test("Unified Endpoint - Invalid GPS Fallback", True)
        return True
    except AssertionError as e:
        print_fail(f"CRITICAL BUG: {e}")
        record_test("Unified Endpoint - Invalid GPS Fallback", False, str(e))
        return False
    except Exception as e:
        print_fail(f"Test failed: {e}")
        record_test("Unified Endpoint - Invalid GPS Fallback", False, str(e))
        return False

def test_cache_reuse():
    """TEST 3: Cache reuse after GPS detection"""
    print_test("Cache Reuse After GPS Detection")
    try:
        # First, send valid GPS to populate cache
        print_info("Step 1: Sending valid GPS to populate cache...")
        payload = {
            "latitude": 51.5074,
            "longitude": -0.1278,
            "accuracy": 15
        }
        response1 = requests.post(f"{BASE_URL}/api/location/gps", json=payload)
        assert response1.status_code == 200
        data1 = response1.json()
        assert data1["source"] == "gps"
        print_pass("Cache populated with GPS data")
        
        # Wait a moment
        time.sleep(1)
        
        # Now call unified endpoint without GPS (should use cache)
        print_info("Step 2: Calling unified endpoint without GPS...")
        response2 = requests.post(f"{BASE_URL}/api/location/detect")
        assert response2.status_code == 200
        data2 = response2.json()
        
        # Should return cached data
        assert data2["source"] == "cached", f"Expected 'cached' source, got '{data2['source']}'"
        assert data2["cached"] == True
        assert data2["city"] == data1["city"], "Cached city should match original"
        
        print_pass("Cache successfully reused")
        print_info(f"Cached location: {data2['city']}, {data2['region']}")
        print_info(f"Original timestamp: {data1['timestamp']}")
        print_info(f"Cached timestamp: {data2['timestamp']}")
        record_test("Cache Reuse", True)
        return True
    except AssertionError as e:
        print_fail(f"Cache test failed: {e}")
        record_test("Cache Reuse", False, str(e))
        return False
    except Exception as e:
        print_fail(f"Test failed: {e}")
        record_test("Cache Reuse", False, str(e))
        return False

def test_ip_fallback():
    """TEST 2b: IP-based fallback (no GPS, no cache)"""
    print_test("IP-Based Fallback")
    try:
        # Call IP endpoint directly
        response = requests.post(f"{BASE_URL}/api/location/ip")
        assert response.status_code == 200
        data = response.json()
        
        assert data["source"] == "ip"
        assert data["cached"] == False
        # IP-based location should have a city (unless API fails)
        print_info(f"IP-based location: {data['city']}, {data['region']}")
        print_info(f"Coordinates: ({data['latitude']}, {data['longitude']})")
        
        if data["city"] and data["city"] != "Unknown":
            print_pass("IP-based geolocation successful")
            record_test("IP Fallback", True)
            return True
        else:
            print_info("IP geolocation returned Unknown (API may have rate limits)")
            record_test("IP Fallback", True, "API returned Unknown")
            return True
    except Exception as e:
        print_fail(f"Test failed: {e}")
        record_test("IP Fallback", False, str(e))
        return False

def test_manual_input():
    """TEST 4: Manual input"""
    print_test("Manual Input")
    try:
        payload = {
            "city": "San Francisco",
            "region": "California"
        }
        response = requests.post(f"{BASE_URL}/api/location/manual", json=payload)
        assert response.status_code == 200
        data = response.json()
        
        assert data["source"] == "manual"
        assert data["city"] == "San Francisco"
        assert data["region"] == "California"
        assert data["latitude"] is None
        assert data["longitude"] is None
        assert data["cached"] == False
        
        print_pass("Manual input accepted")
        print_info(f"Manual location: {data['city']}, {data['region']}")
        record_test("Manual Input", True)
        return True
    except Exception as e:
        print_fail(f"Test failed: {e}")
        record_test("Manual Input", False, str(e))
        return False

def test_out_of_range_coordinates():
    """TEST 5b: Out of range coordinates"""
    print_test("Out of Range Coordinates Rejection")
    try:
        # Test latitude out of range
        payload = {
            "latitude": 95.0,  # Invalid: > 90
            "longitude": 50.0,
            "accuracy": 10
        }
        response = requests.post(f"{BASE_URL}/api/location/gps", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["source"] == "unknown", "Out of range latitude should be rejected"
        print_pass("Out of range latitude rejected")
        
        # Test longitude out of range
        payload = {
            "latitude": 45.0,
            "longitude": 200.0,  # Invalid: > 180
            "accuracy": 10
        }
        response = requests.post(f"{BASE_URL}/api/location/gps", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["source"] == "unknown", "Out of range longitude should be rejected"
        print_pass("Out of range longitude rejected")
        
        record_test("Out of Range Coordinates", True)
        return True
    except Exception as e:
        print_fail(f"Test failed: {e}")
        record_test("Out of Range Coordinates", False, str(e))
        return False

def print_summary():
    """Print test summary"""
    print(f"\n{COLORS['BLUE']}{'='*60}{COLORS['RESET']}")
    print(f"{COLORS['BLUE']}TEST SUMMARY{COLORS['RESET']}")
    print(f"{COLORS['BLUE']}{'='*60}{COLORS['RESET']}")
    
    total = test_results["passed"] + test_results["failed"]
    pass_rate = (test_results["passed"] / total * 100) if total > 0 else 0
    
    print(f"\nTotal Tests: {total}")
    print(f"{COLORS['GREEN']}Passed: {test_results['passed']}{COLORS['RESET']}")
    print(f"{COLORS['RED']}Failed: {test_results['failed']}{COLORS['RESET']}")
    print(f"Pass Rate: {pass_rate:.1f}%")
    
    if test_results["failed"] > 0:
        print(f"\n{COLORS['RED']}FAILED TESTS:{COLORS['RESET']}")
        for test in test_results["tests"]:
            if not test["passed"]:
                print(f"  - {test['name']}: {test['details']}")
    
    print(f"\n{COLORS['BLUE']}{'='*60}{COLORS['RESET']}")
    
    if test_results["failed"] == 0:
        print(f"{COLORS['GREEN']}✓ ALL TESTS PASSED!{COLORS['RESET']}")
        return True
    else:
        print(f"{COLORS['RED']}✗ SOME TESTS FAILED{COLORS['RESET']}")
        return False

def main():
    """Run all tests"""
    print(f"\n{COLORS['BLUE']}{'='*60}{COLORS['RESET']}")
    print(f"{COLORS['BLUE']}HYBRID LOCATION DETECTION - COMPREHENSIVE TEST SUITE{COLORS['RESET']}")
    print(f"{COLORS['BLUE']}{'='*60}{COLORS['RESET']}")
    print(f"Testing backend at: {BASE_URL}")
    print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # Run all tests in order
    test_health_check()
    test_valid_gps_input()
    test_invalid_gps_zero_zero()  # CRITICAL TEST
    test_unified_endpoint_with_valid_gps()
    test_unified_endpoint_with_invalid_gps()  # CRITICAL TEST
    test_cache_reuse()
    test_ip_fallback()
    test_manual_input()
    test_out_of_range_coordinates()
    
    # Print summary
    all_passed = print_summary()
    
    return 0 if all_passed else 1

if __name__ == "__main__":
    exit(main())
