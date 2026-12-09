"""Resolve common event dates relative to the selected location's local forecast time."""
from datetime import date, timedelta
import re


def planning_window(record, purpose):
    w=record['weather']; d=w['daily']; today=date.fromisoformat(w['current']['time'][:10]); text=purpose.casefold()
    available=[date.fromisoformat(t) for t in d['time']]
    explicit=re.findall(r'\b\d{4}-\d{2}-\d{2}\b',text)
    requested=[]; label='available forecast (event date unspecified)'; resolved=False
    if explicit:
        try: requested=[date.fromisoformat(t) for t in explicit]
        except ValueError: return {'label':'Invalid date supplied','days':[],'missing':[], 'resolved':True}
        if len(requested)==2 and re.search(r'\b(to|through|until)\b',text) and 0<=(requested[1]-requested[0]).days<=31:
            requested=[requested[0]+timedelta(days=i) for i in range((requested[1]-requested[0]).days+1)]
        label='requested dates'; resolved=True
    elif re.search(r'\bnext weekend\b',text):
        sat=today+timedelta(days=(5-today.weekday())%7+7); requested=[sat,sat+timedelta(days=1)]; label='next weekend (Saturday–Sunday)'; resolved=True
    elif re.search(r'\b(this )?weekend\b',text):
        sat=today+timedelta(days=5-today.weekday() if today.weekday()>=5 else (5-today.weekday())%7); requested=[sat,sat+timedelta(days=1)]; label='this weekend (Saturday–Sunday)'; resolved=True
    elif 'day after tomorrow' in text:
        requested=[today+timedelta(days=2)]; label='day after tomorrow'; resolved=True
    elif re.search(r'\btomorrow\b',text):
        requested=[today+timedelta(days=1)]; label='tomorrow'; resolved=True
    elif re.search(r'\btoday\b|\btonight\b',text):
        requested=[today]; label='today (daily outlook, not event-hour forecast)'; resolved=True
    elif re.search(r'\bnext week\b',text):
        monday=today+timedelta(days=7-today.weekday()); requested=[monday+timedelta(days=i) for i in range(7)]; label='next calendar week'; resolved=True
    elif re.search(r'\bnext month\b|\bnext year\b',text):
        return {'label':'Requested period outside the seven-day forecast; confirm actual dates','days':[],'missing':[], 'resolved':True}
    else:
        requested=available
    days=[x.isoformat() for x in requested if x in available and x>=today]
    missing=[x.isoformat() for x in requested if x not in available or x<today]
    return {'label':label,'days':days,'missing':missing,'resolved':resolved}


def daily_rows(record, window):
    d=record['weather']['daily']; rows=[]
    for i,t in enumerate(d['time']):
        if t not in window['days']: continue
        rows.append({'date':t, **{k:d[k][i] for k in ('temperature_2m_min','temperature_2m_max','precipitation_probability_max','precipitation_sum','weather_code','wind_speed_10m_max','uv_index_max') if k in d}})
    return rows
