---
name: travel-planner
description: 'Plan what to pack for a trip based on real-time weather at the destination. Checks current weather, then provides packing recommendations for clothing, accessories, and essentials. Triggers on: travel, pack, packing, trip, vacation, what to bring, luggage, suitcase, destination, journey.'
argument-hint: 'A destination city and optional trip duration, e.g. "Tokyo" or "London --days 5"'
---

# Travel Packing Planner Skill

## When to Use
- User is planning a trip and wants to know what to pack
- User asks what clothes/gear to bring based on weather
- User mentions a destination and packing or luggage

## Procedure

1. Accept `--destination` (required) and `--days` (optional, default 3)
2. Fetch live weather from the weather skill's get_weather.py
3. Analyze conditions (temperature, rain, wind, humidity)
4. Generate packing recommendations by category

## Running the Script

```bash
python scripts/travel_planner.py --destination "Tokyo"
python scripts/travel_planner.py --destination "London" --days 7
python scripts/travel_planner.py --destination "Reykjavik, Iceland" --days 5
```

## Output Format

```json
{
  "success": true,
  "destination": "Tokyo",
  "country": "Japan",
  "weather": { "temperature_c": 22, "conditions": "Partly cloudy", ... },
  "trip_days": 3,
  "packing_list": {
    "clothing": ["Light layers", "T-shirts", ...],
    "outerwear": ["Light jacket"],
    "footwear": ["Comfortable walking shoes"],
    "accessories": ["Sunglasses", "Hat"],
    "essentials": ["Sunscreen", "Reusable water bottle"]
  },
  "advice": "Mild and pleasant weather — pack light layers you can add or remove."
}
```
