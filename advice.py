"""Weather-grounded fallback and intent selection, independent of the LLM."""
import re
from plan_context import planning_window, daily_rows
from weather_api import weather_description

def intent(purpose):
    s=purpose.casefold()
    if re.search(r'\b(emergency|emergencies|urgent|ambulance|evacuation|medical emergency)\b',s): return 'emergency'
    if re.search(r'\b(wedding|marriage|marraige|ceremony|reception|engagement)\b',s): return 'event'
    if re.search(r'\b(trip|travel|tour|visit|visiting|pilgrimage|pilgrim|vacation|holiday|temple|sightseeing|trek|hike)\b',s): return 'travel'
    return 'general'

def categories(purpose):
    return ['Restaurants','Transport']+({'travel':['Attractions & pilgrimage','Hotels'],'event':['Event venues','Hotels']}.get(intent(purpose),[]))

def suggestions(record,purpose):
    w=record['weather']; c=w['current']; window=planning_window(record,purpose); rows=daily_rows(record,window); out=[]
    if intent(purpose)=='emergency':
        out.extend(['If anyone is in immediate danger, contact local emergency services now (112 in India). Do not wait for this weather app or its AI response.', 'For essential travel, check official alerts and current road conditions; avoid flooded roads and exposed areas during thunderstorms. Take a charged phone and essential medicines if readily available, without delaying emergency assistance.', 'The word emergency alone does not identify the type or time of the emergency. Specify the situation for more tailored weather-related guidance. Weather forecasts cannot establish that a route is safe.'])
        if not window['resolved']:
            window={**window,'days':[c['time'][:10]],'label':'today (daily outlook, not immediate conditions)'}
            rows=daily_rows(record,window)
    if window['resolved']:
        out.append('Planning period: '+window['label']+'. '+(', '.join(window['days']) or 'No matching forecast dates')+'.')
    if window['resolved'] and not rows:
        out.append('No weather-specific conclusions can be made for this period. Confirm the dates or recheck closer to the event.')
    if window['missing']:
        out.append('Forecast not available for '+', '.join(window['missing'])+'. No weather-specific conclusions for those dates; recheck closer to the event.')
    if rows and purpose:
        def show(v,unit): return 'unavailable' if v is None else f'{v:g}{unit}'
        for row in rows:
            if window['resolved']:
                out.append(f"{row['date']}: {show(row.get('temperature_2m_min'),'°C')} to {show(row.get('temperature_2m_max'),'°C')}; {weather_description(row.get('weather_code'))}; peak hourly precipitation chance {show(row.get('precipitation_probability_max'),'%')}.")
        cold=[x['date'] for x in rows if x.get('temperature_2m_min') is not None and x['temperature_2m_min']<=15]
        hot=[x['date'] for x in rows if x.get('temperature_2m_max') is not None and x['temperature_2m_max']>=32]
        wet=[x['date'] for x in rows if (x.get('precipitation_probability_max') or 0)>=40 or (x.get('precipitation_sum') or 0)>0]
        if cold: out.append('Pack a sweater or jacket, scarf and layers for '+', '.join(cold)+'.')
        if hot: out.append('Carry water, sunscreen and a hat; choose breathable clothing and shaded arrangements on '+', '.join(hot)+'.')
        if wet: out.append('Carry an umbrella or raincoat and waterproof shoes; keep a covered backup for '+', '.join(wet)+'.')
        if any(x.get('weather_code') in (95,96,99) for x in rows): out.append('Thunderstorms appear in the relevant outlook. Check official warnings and postpone exposed activities if advised.')
        if not (cold or hot or wet): out.append('Choose comfortable clothing and carry water; check the event-hour forecast before leaving.')
    elif not purpose:
        t=c.get('temperature_2m')
        if t is not None and t<=15: out.append('Carry a sweater or jacket for the current cool conditions.')
        elif t is not None and t>=32: out.append('Carry water, wear breathable clothing and take shade breaks.')
        else: out.append('Wear comfortable layers and carry water.')
        if (c.get('precipitation') or 0)>0: out.append('Carry an umbrella or raincoat.')
    if intent(purpose)=='event': out.extend(['For the wedding, choose weather-appropriate festive clothing and comfortable footwear; bring a small umbrella if needed.','Arrange a covered backup venue and protect decorations and electrical equipment. Plan guest hydration, shade and covered transport as needed.'])
    if intent(purpose)=='travel': out.extend(['Pack weather-appropriate layers, comfortable shoes, water, a phone charger and essential medicines.','Check transport schedules, venue opening hours and official weather alerts before leaving; maps show mapped facilities, not live services.'])
    if intent(purpose)!='emergency':
        out.append('Recheck the event-hour forecast near your actual event or travel date. Daily chance is the maximum hourly probability, not the probability of rain over the whole day.')
    return out
