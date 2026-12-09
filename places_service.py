"""Nearby facilities and optional, mapped public transport route segments."""
import html
import math
import requests
import folium

CATEGORIES = {
    'Restaurants': 'catering.restaurant',
    'Transport': 'public_transport,airport.international,airport.terminal',
    'Railway stations': 'public_transport.train',
    'Bus stands & stops': 'public_transport.bus',
    'Airports': 'airport.international,airport.terminal,airport',
    'Attractions & pilgrimage': 'tourism.attraction,religion',
    'Hotels': 'accommodation.hotel',
    'Event venues': 'activity.events_venue',
}
TRANSPORT_GROUPS = ['Railway stations', 'Bus stands & stops', 'Airports']
ROUTE_MODES = {'Railway stations': 'train', 'Bus stands & stops': 'bus'}
OVERPASS_URL = 'https://overpass-api.de/api/interpreter'


def nearby(lat, lon, category, radius, key):
    if not key or key.startswith('your_'):
        raise ValueError('Set GEOAPIFY_API_KEY in .env to enable nearby maps.')
    try:
        r = requests.get('https://api.geoapify.com/v2/places', params={
            'categories': CATEGORIES[category], 'filter': f'circle:{lon},{lat},{radius*1000}',
            'bias': f'proximity:{lon},{lat}', 'limit': 50, 'apiKey': key}, timeout=(4,15))
        r.raise_for_status()
        data = r.json()
        if not isinstance(data.get('features'), list):
            raise ValueError('Places provider returned no feature list.')
    except (requests.RequestException, ValueError) as e:
        raise ValueError('Places service unavailable; verify key, connection and quota.') from e
    results = []
    for f in data['features']:
        p = f.get('properties', {}); g = f.get('geometry', {})
        if g.get('type') != 'Point':
            continue
        x, y = g['coordinates'][:2]
        name = p.get('name') or p.get('address_line1') or 'Unnamed mapped facility'
        results.append({'name': name, 'address': p.get('formatted', ''), 'latitude': y,
                        'longitude': x, 'distance_m': p.get('distance'),
                        'categories': p.get('categories', [])})
    return results


def mapped_routes(lat, lon, mode, radius):
    """Local portions of OSM route relations, not computed or scheduled journeys."""
    if mode not in ('bus', 'train'):
        raise ValueError('Unsupported route mode.')
    lat, lon = float(lat), float(lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError('Invalid coordinates.')
    # Limit optional public Overpass queries to a small, local area.
    km = min(5., max(0.5, float(radius)))
    dy = km / 110.57
    dx = km / (111.32 * max(0.05, math.cos(math.radians(lat))))
    bbox = f'{max(-90,lat-dy):.6f},{max(-180,lon-dx):.6f},{min(90,lat+dy):.6f},{min(180,lon+dx):.6f}'
    query = f'[out:json][timeout:12];relation["type"="route"]["route"="{mode}"]({bbox});out geom({bbox}) 30;'
    try:
        response = requests.post(OVERPASS_URL, data={'data': query},
                                 headers={'User-Agent': 'AeroWeather-StudentPrototype/2.1'}, timeout=(4,18))
        response.raise_for_status()
        data = response.json()
        if data.get('remark') or not isinstance(data.get('elements'), list):
            raise ValueError('Incomplete route response.')
    except (requests.RequestException, ValueError) as e:
        raise ValueError('Mapped routes are temporarily unavailable. Station and stop maps remain usable.') from e
    routes = []
    for item in data['elements']:
        tags = item.get('tags', {})
        if item.get('type') != 'relation' or tags.get('route') != mode:
            continue
        segments = []
        for member in item.get('members', []):
            if member.get('type') != 'way':
                continue
            segment = []
            # Null coordinates mark gaps outside the output bbox. Never bridge them.
            for point in member.get('geometry', []) or []:
                if isinstance(point, dict) and 'lat' in point and 'lon' in point:
                    segment.append([point['lat'], point['lon']])
                else:
                    if len(segment) >= 2:
                        segments.append(segment)
                    segment = []
            if len(segment) >= 2:
                segments.append(segment)
        if segments:
            routes.append({'osm_relation_id': item['id'], 'mode': mode,
                           'name': tags.get('name') or tags.get('ref') or 'Unnamed mapped route',
                           'ref': tags.get('ref', ''), 'from': tags.get('from', ''),
                           'to': tags.get('to', ''), 'segments': segments})
    return routes


def map_html(lat, lon, places, category, routes=None):
    m = folium.Map(location=[lat, lon], zoom_start=13, tiles='OpenStreetMap', control_scale=True)
    folium.Marker([lat,lon], tooltip='Selected forecast point',
                  icon=folium.Icon(color='blue',icon='info-sign')).add_to(m)
    colors = {'Restaurants':'red','Transport':'green','Railway stations':'darkpurple',
              'Bus stands & stops':'green','Airports':'orange','Attractions & pilgrimage':'purple',
              'Hotels':'orange','Event venues':'darkblue'}
    icons = {'Railway stations':'train','Bus stands & stops':'bus','Airports':'plane'}
    for p in places:
        name = html.escape(str(p['name'])); addr = html.escape(str(p['address']))
        opts = {'color': colors.get(category,'gray')}
        if category in icons:
            opts.update(icon=icons[category], prefix='fa')
        folium.Marker([p['latitude'],p['longitude']],tooltip=name,
                      popup=folium.Popup(f'<b>{name}</b><br>{addr}',max_width=280),
                      icon=folium.Icon(**opts)).add_to(m)
    bounds = [[lat,lon]] + [[p['latitude'],p['longitude']] for p in places]
    for route in routes or []:
        label = html.escape(str(route['name']))
        for segment in route['segments']:
            folium.PolyLine(segment, color='#7844b4' if route['mode']=='train' else '#008e67',
                            weight=4, opacity=0.75, tooltip=label).add_to(m)
            bounds.extend(segment)
    if len(bounds)>1:
        m.fit_bounds(bounds,max_zoom=15)
    return m.get_root().render()
