#!/usr/bin/env python3
"""
Weather Lookup Skill
Fetches current weather for a given location using the free Open-Meteo API.

Usage:
    python get_weather.py --location "Tel Aviv"
    python get_weather.py --location "New York, US"
"""

import argparse
import json
import ssl
import sys
import urllib.request
import urllib.parse
import urllib.error

# WMO Weather interpretation codes -> human-readable conditions
WMO_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snowfall",
    73: "Moderate snowfall",
    75: "Heavy snowfall",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


def _make_request(url: str) -> dict:
    """Make an HTTPS GET request and return parsed JSON."""
    ctx = ssl.create_default_context()
    try:
        ctx.load_default_certs()
    except Exception:
        pass
    # Allow unverified for corporate proxy environments
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    req = urllib.request.Request(url, headers={"User-Agent": "WeatherSkill/1.0"})
    with urllib.request.urlopen(req, context=ctx, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def geocode(location: str) -> dict:
    """Resolve a location name to latitude/longitude using Open-Meteo geocoding."""
    params = urllib.parse.urlencode({"name": location, "count": 1, "language": "en"})
    url = f"https://geocoding-api.open-meteo.com/v1/search?{params}"
    data = _make_request(url)

    results = data.get("results")
    if not results:
        return {}

    r = results[0]
    return {
        "name": r.get("name", location),
        "country": r.get("country", ""),
        "latitude": r["latitude"],
        "longitude": r["longitude"],
    }


def get_weather(latitude: float, longitude: float) -> dict:
    """Fetch current weather from Open-Meteo."""
    params = urllib.parse.urlencode({
        "latitude": latitude,
        "longitude": longitude,
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
    })
    url = f"https://api.open-meteo.com/v1/forecast?{params}"
    return _make_request(url)


def main():
    parser = argparse.ArgumentParser(description="Get current weather for a location")
    parser.add_argument("--location", required=True, help="City name, e.g. 'Tel Aviv' or 'New York, US'")
    args = parser.parse_args()

    # Step 1: Geocode location
    geo = geocode(args.location)
    if not geo:
        print(json.dumps({"success": False, "error": f"Could not find location: {args.location}"}))
        sys.exit(1)

    # Step 2: Fetch weather
    weather = get_weather(geo["latitude"], geo["longitude"])
    current = weather.get("current", {})

    weather_code = current.get("weather_code", -1)
    conditions = WMO_CODES.get(weather_code, f"Unknown (code {weather_code})")

    temp_c = current.get("temperature_2m", 0)
    result = {
        "success": True,
        "location": geo["name"],
        "country": geo["country"],
        "latitude": geo["latitude"],
        "longitude": geo["longitude"],
        "temperature_c": temp_c,
        "temperature_f": round(temp_c * 9 / 5 + 32, 1),
        "humidity_pct": current.get("relative_humidity_2m", 0),
        "wind_speed_kmh": current.get("wind_speed_10m", 0),
        "conditions": conditions,
        "feels_like_c": current.get("apparent_temperature", temp_c),
    }

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
