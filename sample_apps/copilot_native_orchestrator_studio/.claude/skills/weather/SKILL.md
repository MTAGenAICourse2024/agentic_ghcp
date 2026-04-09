---
name: weather
description: 'Get current weather conditions for any city or location worldwide. Returns temperature, humidity, wind, and conditions. Triggers on: weather, temperature, forecast, climate, rain, sunny, cloudy, wind, humidity.'
argument-hint: 'A city name, e.g. "Tel Aviv" or "New York"'
---

# Weather Lookup Skill

## When to Use
- User asks for current weather in a city or location
- User wants to know temperature, humidity, wind, or conditions
- Another skill needs weather data (e.g., travel planner)

## Procedure

1. Accept a `--location` argument (city name or "city, country")
2. Query the Open-Meteo geocoding API then weather API (free, no API key needed)
3. Return structured JSON with temperature, conditions, humidity, wind speed

## Running the Script

```bash
python scripts/get_weather.py --location "Tel Aviv"
python scripts/get_weather.py --location "New York"
python scripts/get_weather.py --location "Tokyo, Japan"
```

## Output Format

```json
{
  "success": true,
  "location": "Tel Aviv",
  "country": "Israel",
  "temperature_c": 28.5,
  "temperature_f": 83.3,
  "humidity_pct": 65,
  "wind_speed_kmh": 18.2,
  "conditions": "Partly cloudy",
  "feels_like_c": 30.1
}
```

## API Used

- **Open-Meteo** (https://open-meteo.com/) — free, no API key, no rate limits for reasonable usage
- Geocoding: `https://geocoding-api.open-meteo.com/v1/search`
- Weather: `https://api.open-meteo.com/v1/forecast`
