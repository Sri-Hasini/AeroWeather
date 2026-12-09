"""Location resolution and weather retrieval. No LLM involved."""
import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone

import requests

GEO_URL = 'https://geocoding-api.open-meteo.com/v1/search'
WEATHER_URL = 'https://api.open-meteo.com/v1/forecast'
CURRENT = 'temperature_2m,relative_humidity_2m,apparent_temperature,is_day,precipitation,weather_code,cloud_cover,surface_pressure,wind_speed_10m,wind_direction_10m,wind_gusts_10m'
HOURLY = 'temperature_2m,apparent_temperature,relative_humidity_2m,precipitation_probability,precipitation,weather_code,wind_speed_10m'
DAILY = 'weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,wind_speed_10m_max,sunrise,sunset,uv_index_max'

class WeatherError(Exception):
    pass


def get_json(url, params):
    try:
        response = requests.get(url, params=params, timeout=20)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or data.get('error'):
            raise WeatherError('The provider returned an invalid response.')
        return data, response.url
    except (requests.RequestException, ValueError) as exc:
        raise WeatherError('Weather service unavailable. Check your connection and try again.') from exc


def norm(value):
    text = unicodedata.normalize('NFKD', str(value or '').casefold())
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return ' '.join(re.findall(r'\w+', text))


def admin_norm(value):
    return re.sub(r'\s+(district|state|province|county)$', '', norm(value))


def place_label(place):
    parts = []
    for key in ('name', 'admin3', 'admin2', 'admin1', 'country'):
        value = place.get(key)
        if value and norm(value) not in [norm(p) for p in parts]:
            parts.append(value)
    return ', '.join(parts) + f" ({place['latitude']:.3f}, {place['longitude']:.3f})"


def search_places(city='', district='', state='', country_code='IN'):
    """Return only compatible candidates; never silently pick the first match."""
    city, district, state = [v.strip() for v in (city, district, state)]
    name = city or re.sub(r'\s+district$', '', district, flags=re.I) or state
    if len(name) < 2:
        raise WeatherError('Enter a city, district or state (at least two characters).')
    code = country_code.strip().upper()
    if code and not re.fullmatch('[A-Z]{2}', code):
        raise WeatherError('Use a two-letter country code, e.g. IN, or leave it empty.')
    params = {'name': name, 'count': 100, 'language': 'en', 'format': 'json'}
    if code:
        params['countryCode'] = code
    data, _ = get_json(GEO_URL, params)
    results = []
    for p in data.get('results', []):
        if not all(k in p for k in ('name', 'latitude', 'longitude')):
            continue
        if code and p.get('country_code', '').upper() != code:
            continue
        # State/district-only searches must resolve to the named administrative area.
        feature = p.get('feature_code', '')
        if not city:
            if district and not feature.startswith(('ADM2', 'ADM3', 'ADM4')):
                continue
            if not district and not feature.startswith('ADM1'):
                continue
            if admin_norm(p['name']) != admin_norm(name):
                continue
        if state and admin_norm(state) != admin_norm(p.get('admin1') or (p['name'] if feature.startswith('ADM1') else '')):
            continue
        if district:
            candidates = [p.get(k) for k in ('admin2', 'admin3', 'admin4')]
            if feature.startswith(('ADM2', 'ADM3', 'ADM4')):
                candidates.append(p['name'])
            if admin_norm(district) not in [admin_norm(v) for v in candidates]:
                continue
        results.append(p)
    return results


def coordinate_place(lat, lon):
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        raise WeatherError('Coordinates are outside the valid range.')
    return {'name': 'Custom coordinates', 'latitude': float(lat), 'longitude': float(lon), 'feature_code': 'POINT'}


def fetch_weather(place):
    params = {'latitude': place['latitude'], 'longitude': place['longitude'],
              'current': CURRENT, 'hourly': HOURLY, 'daily': DAILY,
              'timezone': 'auto', 'forecast_days': 7,
              'temperature_unit': 'celsius', 'wind_speed_unit': 'kmh', 'precipitation_unit': 'mm'}
    data, url = get_json(WEATHER_URL, params)
    for section in ('current', 'hourly', 'daily'):
        if not isinstance(data.get(section), dict) or not data[section].get('time'):
            raise WeatherError(f'Missing {section} data from provider.')
    for section, fields in (('current', CURRENT), ('hourly', HOURLY), ('daily', DAILY)):
        for field in fields.split(','):
            if field not in data[section]:
                raise WeatherError(f'Missing {section}.{field} from provider.')
    for section in ('hourly', 'daily'):
        length = len(data[section]['time'])
        if any(not isinstance(v, list) or len(v) != length for v in data[section].values()):
            raise WeatherError(f'Incomplete {section} data from provider.')
    record = {'source': 'Open-Meteo', 'data_type': 'Model-based estimates and forecasts',
              'retrieved_at_utc': datetime.now(timezone.utc).isoformat(),
              'location': place, 'request_url': url, 'weather': data}
    record['snapshot_id'] = hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return record


def weather_description(code):
    labels = {0:'Clear sky',1:'Mainly clear',2:'Partly cloudy',3:'Overcast',45:'Fog',48:'Depositing rime fog',51:'Light drizzle',53:'Moderate drizzle',55:'Dense drizzle',56:'Light freezing drizzle',57:'Dense freezing drizzle',61:'Light rain',63:'Moderate rain',65:'Heavy rain',66:'Light freezing rain',67:'Heavy freezing rain',71:'Light snow',73:'Moderate snow',75:'Heavy snow',77:'Snow grains',80:'Light rain showers',81:'Moderate rain showers',82:'Violent rain showers',85:'Light snow showers',86:'Heavy snow showers',95:'Thunderstorm',96:'Thunderstorm with slight hail',99:'Thunderstorm with heavy hail'}
    return labels.get(code, 'Not available / unknown')


def hourly_window(record, hours=24):
    data = record['weather']
    hourly = data['hourly']
    now = data['current']['time']
    indices = [i for i, t in enumerate(hourly['time']) if t >= now][:hours]
    return {k: [v[i] for i in indices] for k, v in hourly.items()}
