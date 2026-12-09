import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from dotenv import load_dotenv
import streamlit as st
import streamlit.components.v1 as components
from weather_api import fetch_weather, coordinate_place, weather_description, hourly_window, place_label
from location_service import countries, divisions, towns, to_place
from places_service import nearby, map_html, mapped_routes, TRANSPORT_GROUPS, ROUTE_MODES
from advice import suggestions, categories
from weather_agent import plan_agent
from evidence_store import save_evidence

load_dotenv(override=True)
st.set_page_config(page_title='AeroWeather | Weather & travel',page_icon='🌤️',layout='wide')
BASE=Path(__file__).parent
@st.cache_data(ttl=86400,show_spinner=False)
def cached_divisions(country,state,username): return divisions(country,username,state)

st.markdown('''<style>
.stApp {background:linear-gradient(155deg,#eef8fc 0%,#f8fbfe 60%,#e2eff9 100%);}
[data-testid="stHeader"]{background:transparent} [data-testid="stSidebar"]{background:#e4f1f7;}
.block-container{max-width:1120px;padding-top:2.3rem;padding-bottom:4rem;}
[data-testid="stMetric"]{background:#ffffffd9;border:1px solid #c8dce6;border-radius:19px;padding:17px;box-shadow:0 8px 25px #2455720b;}
[data-testid="stMetricValue"]{color:#123b50;font-weight:650;}
.stButton button,.stDownloadButton button{border-radius:12px;font-weight:600;}
.cloudhero{position:relative;overflow:hidden;border-radius:26px;min-height:220px;background:linear-gradient(120deg,#155775,#4a93b4 70%,#99cce2);color:#fff;padding:32px 28px;isolation:isolate;box-shadow:0 16px 34px #24648524;}
.cloudhero.rain{background:linear-gradient(120deg,#203c58,#526b84,#7f97ab)} .cloudhero.clear{background:linear-gradient(120deg,#116e97,#49a7d3,#b2dcf0)} .cloudhero.night{background:linear-gradient(120deg,#192945,#3b526c,#627b93)}
.cloudhero .copy{position:relative;z-index:2;max-width:80%;} .cloudhero h1{font-size:clamp(2rem,5vw,3.4rem);color:white;line-height:1.12;margin:10px 0;padding:0;} .cloudhero p{color:#edf9ff;font-size:1rem;}
.cloud{position:absolute;background:#ffffff35;width:175px;height:53px;border-radius:70px;right:-190px;animation:drift 33s linear infinite;z-index:0;filter:blur(1px);}
.cloud:before,.cloud:after{content:'';position:absolute;background:inherit;border-radius:50%;} .cloud:before{width:77px;height:77px;left:25px;top:-37px}.cloud:after{width:94px;height:94px;right:15px;top:-49px}
.c1{top:45%;animation-delay:-9s}.c2{top:76%;animation-delay:-23s;animation-duration:42s;opacity:.65;transform:scale(1.35)} .c3{top:27%;animation-delay:-16s;animation-duration:55s;opacity:.55;transform:scale(.8)}
@keyframes drift{from{right:-230px}to{right:110%}} @media(prefers-reduced-motion:reduce){.cloud{animation:none;right:8%}.c2{right:45%}.c3{right:22%}}
</style>''',unsafe_allow_html=True)

def hero(title,subtitle,kind='clear',tag='AEROWEATHER / WEATHER INTELLIGENCE'):
    import html
    st.markdown(f'<div class="cloudhero {kind}"><div class="cloud c1"></div><div class="cloud c2"></div><div class="cloud c3"></div><div class="copy"><small>{html.escape(tag)}</small><h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p></div></div>',unsafe_allow_html=True)

def select_row(label,rows,key):
    lookup={str(r['geonameId']):r for r in rows}
    value=st.selectbox(label,[None]+list(lookup),format_func=lambda v:'Select / not available' if v is None else lookup[v]['name']+(f" ({lookup[v].get('adminName2')})" if lookup[v].get('fcode','').startswith('PPL') and lookup[v].get('adminName2') else ''),key=key)
    return lookup.get(value)

with st.sidebar:
    st.title('AeroWeather')
    st.caption('WEATHER • PLANNING • DISCOVERY')
    mode=st.radio('Location mode',['Country / state / district','Coordinates'])
    place=None
    if mode=='Coordinates':
        lat=st.number_input('Latitude',-90.,90.,16.9891,format='%.5f'); lon=st.number_input('Longitude',-180.,180.,82.2475,format='%.5f')
        place=coordinate_place(lat,lon)
    else:
        names=dict(countries()); codes=list(names)
        code=st.selectbox('1. Country',codes,index=codes.index('IN'),format_func=names.get)
        user=os.getenv('GEONAMES_USERNAME','')
        try:
            states=cached_divisions(code,None,user)
            state=select_row('2. State / province',states,'state_'+code)
            if not states: st.info('No first-level regions listed by GeoNames; use town search or coordinates.')
            district=None
            if state:
                districts=cached_divisions(code,state['geonameId'],user)
                district=select_row('3. District / county',districts,'district_'+str(state['geonameId']))
                if not districts: st.caption('No second-level divisions listed for this region.')
                place=to_place(district or state,names[code],state,district)
            elif states: st.caption('Select a state to unlock its districts.')
            term=st.text_input('4. City / town (optional)',key=f'town_{code}_{state and state.get("geonameId")}_{district and district.get("geonameId")}',placeholder='Search for a more precise point')
            if len(term.strip())>=2:
                querykey=(code,state and state['geonameId'],district and district['geonameId'],term.strip())
                if st.button('Find town',key='find_town'):
                    st.session_state['towns']=(querykey,towns(code,state,district,term.strip(),user))
                cached=st.session_state.get('towns')
                if cached and cached[0]==querykey:
                    town=select_row('Confirm town',cached[1],'town_choice_'+str(querykey))
                    if not cached[1]: st.warning('No matching town found.')
                    if town: place=to_place(town,names[code],state,district)
                    else: place=None
                else: place=None
        except Exception as e:
            st.warning(str(e) if type(e).__name__=='LocationError' else 'Location service unavailable. Try coordinates.')
            st.caption('See README for GeoNames setup.')
    purpose=st.text_area('Purpose of searching (optional)',placeholder='Wedding this weekend, a trip, visiting temples…',max_chars=600)
    use_ai=st.checkbox('Use AI for personalized suggestions',value=bool(os.getenv('GEMINI_API_KEY')),help='When enabled, your purpose and selected forecast are sent to Google Gemini. Avoid private information.')
    radius=st.select_slider('Nearby map radius (km)',options=[2,5,10,20,30],value=10)
    if place: st.caption('Point: '+place_label(place))
    submit=st.button('Get weather & suggestions',type='primary',disabled=place is None,use_container_width=True)
    st.caption('Location hierarchy: GeoNames · Maps: OpenStreetMap / Geoapify')
    st.caption('Weather searches and advice are saved locally for verification. Avoid entering personal details in the purpose field.')

if submit:
    st.session_state.pop('bundle',None)
    try:
        with st.spinner('Retrieving weather data…'):
            record=fetch_weather(place)
        st.session_state['bundle']={'record':record,'purpose':purpose,'radius':radius,'advice':suggestions(record,purpose),'ai':None,'use_ai':use_ai,'ai_attempted':False,'results':{}}
        st.session_state['selection']=(place,purpose,radius,use_ai)
    except Exception: st.error('Weather service unavailable or response incomplete. Please retry.')

bundle=st.session_state.get('bundle')
if not bundle:
    hero('Weather for every plan.','Find your destination, understand the forecast, and prepare for your day.')
    st.info('Choose your country, state and district, or use coordinates. Enter an optional purpose and select Get weather & suggestions.')
    a,b,c=st.columns(3); a.subheader('01 / Weather'); a.write('Current conditions and a clear seven-day outlook.'); b.subheader('02 / Plan'); b.write('Packing, travel and event precautions tailored to your purpose.'); c.subheader('03 / Explore'); c.write('Nearby food, transport and relevant destinations.')
    st.stop()
if st.session_state.get('selection')!=(place,purpose,radius,use_ai): st.info('Showing the previous search. Select Get weather & suggestions to apply your changes.')
r=bundle['record']; w=r['weather']; c=w['current']; d=w['daily']; h=hourly_window(r,1); p=r['location']; purpose=bundle['purpose']; radius=bundle['radius']; use_ai=bundle.get('use_ai',st.session_state.get('selection',(None,None,None,False))[3])
code=c.get('weather_code'); kind='night' if c.get('is_day')==0 else ('rain' if code is not None and code>=51 else 'clear')
def val(x,unit): return 'Unavailable' if x is None else f'{x:g}{unit}' if isinstance(x,(int,float)) else str(x)+unit
hero(val(c.get('temperature_2m'),'°C')+'  ·  '+weather_description(code),place_label(p),kind,'CURRENT CONDITIONS / MODEL ESTIMATE')
st.caption(f"Local weather time: {c['time']} ({w.get('timezone','unknown')}) · Retrieved UTC: {r['retrieved_at_utc']} · Open-Meteo model estimates")
prob=(h.get('precipitation_probability') or [None])[0]; probtime=(h.get('time') or ['Unavailable'])[0]
metrics={'temperature_c':c.get('temperature_2m'),'humidity_pct':c.get('relative_humidity_2m'),'precipitation_mm':c.get('precipitation'),'next_hour_precipitation_probability_pct':prob,'probability_valid_local':probtime}
a,b,cc,dd=st.columns(4); a.metric('Temperature',val(metrics['temperature_c'],'°C')); b.metric('Humidity',val(metrics['humidity_pct'],'%')); cc.metric('Precipitation',val(metrics['precipitation_mm'],' mm')); dd.metric('Precipitation chance',val(prob,'%'))
st.caption(f"Precipitation amount: provider current interval ({c.get('interval','unknown')} seconds). Chance: forecast for the hour ending {probtime}, for more than 0.1 mm precipitation; includes snow where relevant, not a guarantee of rain.")
st.subheader('Seven-day outlook')
# No graphs: compact daily table.
st.dataframe([{'Date':day,'Condition':weather_description(d['weather_code'][i]),'Low °C':d['temperature_2m_min'][i],'High °C':d['temperature_2m_max'][i],'Peak hourly precipitation chance (%)':d['precipitation_probability_max'][i]} for i,day in enumerate(d['time'])],hide_index=True,use_container_width=True)
st.caption('District/state selections represent a single reference point, not the entire region. Daily chance is the maximum hourly probability.')
st.subheader('Suggestions for your plan')
if purpose: st.write('Purpose: '+purpose)
for item in bundle['advice']: st.write('• '+item)
# Save the original forecast before slower requests. No technical UI for users.
results=bundle.setdefault('results',{})
map_categories=list(dict.fromkeys(cat for group in categories(purpose) for cat in (TRANSPORT_GROUPS if group=='Transport' else [group])))

def archive_evidence():
    poi_evidence={}
    route_evidence={}
    for cat in map_categories:
        entry=results.get(('places',cat))
        if entry is not None:
            poi_evidence[cat]=entry[1] if entry[0] else {'status':'unavailable'}
        mode=ROUTE_MODES.get(cat)
        entry=results.get(('routes',mode)) if mode else None
        if entry is not None:
            route_evidence[mode]=({'source':'OpenStreetMap / Overpass','routes':entry[1],'query_area':'local bounding box','radius_approx_km':min(radius,5)} if entry[0] else {'status':'unavailable','source':'OpenStreetMap / Overpass'})
    evidence={'schema_version':2,'record':r,'displayed_metrics':metrics,'purpose':purpose,'rule_suggestions':bundle['advice'],'ai':bundle['ai'],'ai_status':('completed' if bundle['ai'] else 'failed' if ('ai','advice') in results else 'not completed'),'places':poi_evidence,'transport_routes':route_evidence,'map_radius_km':radius}
    try:
        save_evidence(evidence)
    except (OSError, ValueError):
        st.warning('Weather is available, but local audit evidence could not be saved. Check project folder permissions and disk space.')

archive_evidence()
ai_enabled=bool(use_ai and os.getenv('GEMINI_API_KEY','').strip() and not os.getenv('GEMINI_API_KEY','').startswith('your_'))
# Reserve UI sections in display order; workers never call Streamlit or mutate session state.
ai_slot=st.empty()
st.subheader('Explore nearby')
st.caption('Nearby facilities and mapped transport routes load automatically for your selected location. Availability varies by source.')
map_slots={}
for cat in map_categories:
    st.markdown('#### '+cat)
    map_slots[cat]=st.empty()


def draw_ai():
    with ai_slot.container():
        if bundle['ai']:
            st.caption('Gemini personalized recommendations')
            st.markdown(bundle['ai']['answer']); st.caption('AI advice is supplementary and has not been independently audited.')
        elif not ai_enabled:
            st.caption('Rule-based advice is active. Configure Gemini and enable AI personalization for additional advice.')
        elif ('ai','advice') in results:
            st.warning('AI personalization unavailable: '+str(results[('ai','advice')][1] or 'No response')+' Weather-based planning advice above is still available.')
        else:
            st.info('Preparing personalized suggestions…')


def draw_map(cat):
    entry=results.get(('places',cat))
    mode=ROUTE_MODES.get(cat)
    route_entry=results.get(('routes',mode)) if mode else None
    with map_slots[cat].container():
        if entry is None and (route_entry is None or not route_entry[0]):
            st.info('Loading nearby facilities…')
            return
        places=entry[1] if entry and entry[0] else []
        routes=route_entry[1] if route_entry and route_entry[0] else []
        if entry is None:
            st.caption('Facility markers are still loading…')
        elif entry[0]:
            st.caption(f'{len(places)} mapped facilities within {radius} km (up to 50 per category; not exhaustive).')
            if not places: st.info('No mapped facilities returned for this category and radius.')
        else:
            st.warning('Nearby facilities unavailable. Check the Geoapify key, connection or quota.')
        if mode:
            if route_entry is None: st.caption('Loading mapped '+mode+' routes…')
            elif not route_entry[0]: st.caption('Mapped routes unavailable; facility markers are still shown when available.')
            elif not routes: st.caption('No mapped route geometry returned. This does not mean no services operate here.')
            else: st.caption(f'{len(routes)} mapped routes (up to 30; local segments only).')
        try:
            components.html(map_html(p['latitude'],p['longitude'],places,cat,routes),height=350,scrolling=False)
        except Exception:
            st.warning('Map rendering unavailable. Facility information is listed below.')
        st.caption('Blue pin = forecast point. Facilities and mapped routes are not live schedules or verified operating services.')
        if places:
            with st.expander('Place names and addresses'):
                for q in places:
                    distance=q.get('distance_m')
                    suffix=f" — {distance/1000:.1f} km straight-line" if isinstance(distance,(int,float)) else ''
                    st.write(q['name']+' — '+q['address']+suffix)
        if routes:
            with st.expander('Mapped route names and references'):
                for route in routes:
                    st.write(route['name']+(' | '+route['ref'] if route['ref'] else '')+(' | '+route['from']+' → '+route['to'] if route['from'] and route['to'] else ''))
                    st.markdown(f"[View source relation](https://www.openstreetmap.org/relation/{int(route['osm_relation_id'])})")


def completed_jobs(jobs):
    """Run independent network calls concurrently; yield successes/failures as they finish."""
    if not jobs:
        return
    with ThreadPoolExecutor(max_workers=min(12,len(jobs))) as pool:
        futures={pool.submit(fn,*args):name for name,(fn,args) in jobs.items()}
        for future in as_completed(futures):
            name=futures[future]
            try:
                value=future.result()
            except Exception as exc:
                # Gemini wrapper emits controlled errors; never expose raw HTTP URLs or credentials.
                msg=str(exc) if name[0]=='ai' and isinstance(exc,RuntimeError) and str(exc).startswith(('Gemini HTTP ','Gemini request timed out.','Gemini network connection failed.','Gemini returned no usable')) else 'Request failed; check configuration or connection.'
                yield name,(False,msg)
            else:
                yield name,(True,value)


# Cache successful map results within this browser session, with bounded size and TTL.
# Failures are not cached across new searches. AI is always tied to the forecast snapshot.
cache=st.session_state.setdefault('parallel_map_cache',{})
now=time.monotonic()
for cache_key,(expiry,_) in list(cache.items()):
    if expiry<=now: cache.pop(cache_key,None)
key=os.getenv('GEOAPIFY_API_KEY','')
lat,lon=p['latitude'],p['longitude']
jobs={}
cache_keys={}
if ai_enabled and not bundle['ai'] and ('ai','advice') not in results:
    jobs[('ai','advice')]=(plan_agent,(purpose,r))
for cat in map_categories:
    job=('places',cat)
    cache_keys[job]=('places',lat,lon,cat,radius,key)
    if job not in results:
        if cache_keys[job] in cache: results[job]=(True,cache[cache_keys[job]][1])
        else: jobs[job]=(nearby,(lat,lon,cat,radius,key))
    mode=ROUTE_MODES.get(cat)
    if mode:
        job=('routes',mode)
        cache_keys[job]=('routes',lat,lon,mode,min(radius,5))
        if job not in results:
            if cache_keys[job] in cache: results[job]=(True,cache[cache_keys[job]][1])
            else: jobs[job]=(mapped_routes,(lat,lon,mode,min(radius,5)))

# First render the weather, fallback suggestions, and placeholders. Then dispatch all jobs.
draw_ai()
for cat in map_categories: draw_map(cat)
if jobs:
    for job,outcome in completed_jobs(jobs):
        results[job]=outcome
        if outcome[0] and job in cache_keys:
            cache[cache_keys[job]]=(time.monotonic()+(600 if job[0]=='places' else 3600),outcome[1])
            while len(cache)>40: cache.pop(next(iter(cache)))
        if job[0]=='ai':
            bundle['ai_attempted']=True
            if outcome[0]: bundle['ai']=outcome[1]
            draw_ai()
            archive_evidence()
        elif job[0]=='places': draw_map(job[1])
        else:
            for cat in map_categories:
                if ROUTE_MODES.get(cat)==job[1]: draw_map(cat)
# Preserve all completed map evidence, including failures, for the independent auditor.
if results: archive_evidence()
