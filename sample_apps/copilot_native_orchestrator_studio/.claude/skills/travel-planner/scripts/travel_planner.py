#!/usr/bin/env python3
"""
Travel Packing Planner
Checks live weather at a destination and recommends what to pack.

Uses the sibling weather skill (get_weather.py) for real-time data,
then applies rule-based logic to suggest clothing, accessories, and essentials.

Usage:
    python travel_planner.py --destination "Tokyo"
    python travel_planner.py --destination "London" --days 7
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

WEATHER_SCRIPT = Path(__file__).resolve().parent.parent.parent / "weather" / "scripts" / "get_weather.py"


def fetch_weather(destination: str) -> dict:
    """Call the weather skill to get current conditions."""
    python = sys.executable
    cmd = [python, str(WEATHER_SCRIPT), "--location", destination]
    result = subprocess.run(
        cmd, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=30,
    )
    if result.returncode != 0:
        return {"success": False, "error": result.stderr.strip() or "Weather lookup failed"}
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return {"success": False, "error": "Could not parse weather response"}


def recommend_packing(weather: dict, days: int) -> dict:
    """Generate packing recommendations based on weather conditions."""
    temp = weather.get("temperature_c", 20)
    humidity = weather.get("humidity_pct", 50)
    wind = weather.get("wind_speed_kmh", 0)
    conditions = weather.get("conditions", "").lower()
    feels_like = weather.get("feels_like_c", temp)

    clothing = []
    outerwear = []
    footwear = []
    accessories = []
    essentials = []
    advice_parts = []

    # ── Temperature-based clothing ──
    if feels_like >= 30:
        clothing += ["Light breathable shirts/tops", "Shorts or light trousers", "Light dress or skirt"]
        advice_parts.append("Hot weather expected — wear light, breathable fabrics.")
    elif feels_like >= 20:
        clothing += ["T-shirts", "Light long-sleeve shirts", "Jeans or chinos"]
        advice_parts.append("Mild and pleasant — pack layers you can add or remove.")
    elif feels_like >= 10:
        clothing += ["Long-sleeve shirts", "Sweaters or fleece", "Trousers"]
        outerwear.append("Medium-weight jacket")
        advice_parts.append("Cool weather — bring layers and a jacket.")
    elif feels_like >= 0:
        clothing += ["Thermal base layers", "Warm sweaters", "Thick trousers"]
        outerwear += ["Warm winter coat", "Scarf"]
        accessories += ["Warm gloves", "Beanie/warm hat"]
        advice_parts.append("Cold weather — dress in warm layers and bring a heavy coat.")
    else:
        clothing += ["Thermal underwear", "Heavy wool sweaters", "Insulated trousers"]
        outerwear += ["Heavy winter parka", "Scarf", "Neck gaiter"]
        accessories += ["Insulated gloves", "Warm beanie", "Hand warmers"]
        advice_parts.append("Freezing conditions — bundle up with insulated layers and protect extremities.")

    # ── Rain / wet conditions ──
    rain_keywords = ("rain", "drizzle", "shower", "thunderstorm")
    if any(k in conditions for k in rain_keywords):
        outerwear.append("Waterproof rain jacket")
        accessories.append("Compact umbrella")
        footwear.append("Waterproof shoes or boots")
        advice_parts.append("Rain is expected — pack waterproof gear.")
    else:
        footwear.append("Comfortable walking shoes")

    # ── Snow ──
    if "snow" in conditions:
        footwear = ["Insulated waterproof boots"]
        accessories.append("Waterproof gloves")
        advice_parts.append("Snow expected — wear waterproof insulated boots.")

    # ── Wind ──
    if wind > 30:
        outerwear.append("Windbreaker")
        advice_parts.append("Strong winds forecasted — bring a windbreaker.")

    # ── Sun / clear ──
    if any(k in conditions for k in ("clear", "sunny", "mainly clear")):
        accessories += ["Sunglasses", "Sun hat or cap"]
        essentials.append("Sunscreen (SPF 30+)")
        advice_parts.append("Sunny skies — protect yourself from UV.")

    # ── Humidity ──
    if humidity > 75:
        essentials.append("Anti-chafe balm or powder")
        advice_parts.append("High humidity — moisture-wicking fabrics recommended.")

    # ── Fog ──
    if "fog" in conditions:
        advice_parts.append("Foggy conditions — visibility may be low, drive carefully.")

    # ── Universal essentials ──
    essentials += ["Reusable water bottle", "Phone charger / power bank", "Travel adapter (if international)"]
    if days > 4:
        essentials.append("Travel-size laundry detergent")
        advice_parts.append(f"For a {days}-day trip, consider packing laundry supplies to travel lighter.")

    if not footwear:
        footwear.append("Comfortable walking shoes")

    # Deduplicate while preserving order
    def dedup(lst):
        seen = set()
        out = []
        for item in lst:
            if item not in seen:
                seen.add(item)
                out.append(item)
        return out

    return {
        "packing_list": {
            "clothing": dedup(clothing),
            "outerwear": dedup(outerwear) if outerwear else ["None needed"],
            "footwear": dedup(footwear),
            "accessories": dedup(accessories) if accessories else ["None special"],
            "essentials": dedup(essentials),
        },
        "advice": " ".join(advice_parts),
    }


def main():
    parser = argparse.ArgumentParser(description="Travel packing planner based on live weather")
    parser.add_argument("--destination", required=True, help="Destination city, e.g. 'Tokyo' or 'London, UK'")
    parser.add_argument("--days", type=int, default=3, help="Trip duration in days (default: 3)")
    args = parser.parse_args()

    # Step 1: Get live weather
    weather = fetch_weather(args.destination)
    if not weather.get("success"):
        print(json.dumps({
            "success": False,
            "error": f"Could not fetch weather for {args.destination}: {weather.get('error', 'unknown')}",
        }))
        sys.exit(1)

    # Step 2: Generate packing list
    recs = recommend_packing(weather, args.days)

    result = {
        "success": True,
        "destination": weather.get("location", args.destination),
        "country": weather.get("country", ""),
        "weather": {
            "temperature_c": weather.get("temperature_c"),
            "temperature_f": weather.get("temperature_f"),
            "feels_like_c": weather.get("feels_like_c"),
            "humidity_pct": weather.get("humidity_pct"),
            "wind_speed_kmh": weather.get("wind_speed_kmh"),
            "conditions": weather.get("conditions"),
        },
        "trip_days": args.days,
        "packing_list": recs["packing_list"],
        "advice": recs["advice"],
    }

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
