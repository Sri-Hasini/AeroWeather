"""Administrative hierarchy via GeoNames; no invented districts or coordinates."""
import requests
import pycountry

class LocationError(Exception):
    pass

def countries():
    return sorted([(c.alpha_2, getattr(c, 'common_name', c.name)) for c in pycountry.countries], key=lambda x:x[1])

def geonames(params, username):
    if not username: raise LocationError('Set GEONAMES_USERNAME in .env and restart.')
    try:
        r=requests.get('https://secure.geonames.org/searchJSON',params={**params,'username':username,'style':'FULL','lang':'en'},timeout=20)
        r.raise_for_status(); data=r.json()
        if 'status' in data: raise LocationError('GeoNames rejected the request. Check account activation or quota.')
        if 'geonames' not in data: raise LocationError('GeoNames returned no result list.')
        return data
    except (requests.RequestException, ValueError) as e: raise LocationError('GeoNames connection failed.') from e

def _hierarchy_request(endpoint, params, username):
    if not username: raise LocationError('Set GEONAMES_USERNAME in .env and restart.')
    try:
        r=requests.get('https://secure.geonames.org/'+endpoint,params={**params,'username':username},timeout=20)
        r.raise_for_status(); data=r.json()
        if 'status' in data or 'geonames' not in data: raise LocationError('GeoNames rejected the request. Check account activation or quota.')
        return data
    except (requests.RequestException,ValueError) as e: raise LocationError('GeoNames connection failed.') from e

def divisions(country, username, state_id=None):
    # Exact parent ID rather than ambiguous country/state text search.
    if state_id is None:
        rows=_hierarchy_request('countryInfoJSON',{'country':country},username)['geonames']
        if not rows: return []
        parent=rows[0]['geonameId']
    else: parent=state_id
    data=_hierarchy_request('childrenJSON',{'geonameId':parent,'maxRows':1000,'style':'FULL'},username)
    rows=data['geonames']; total=int(data.get('totalResultsCount',len(rows)))
    if total>len(rows) or len(rows)>=1000: raise LocationError('Administrative list may be incomplete due to provider limits; use coordinate search.')
    level='ADM1' if state_id is None else 'ADM2'
    return sorted([r for r in rows if r.get('fcode')==level and r.get('countryCode',country)==country],key=lambda x:x['name'].casefold())

def towns(country, state, district, term, username):
    q={'country':country,'featureClass':'P','name':term,'maxRows':50,'orderby':'population'}
    if state and state.get('adminCode1'): q['adminCode1']=state['adminCode1']
    if district and district.get('adminCode2'): q['adminCode2']=district['adminCode2']
    return geonames(q,username)['geonames']

def to_place(row,country_name,state=None,district=None):
    return {'name':row['name'],'latitude':float(row['lat']),'longitude':float(row['lng']),
            'country':country_name,'country_code':row.get('countryCode'),
            'admin1':state['name'] if state else row.get('adminName1'),
            'admin2':district['name'] if district else row.get('adminName2'),
            'feature_code':row.get('fcode'),'geoname_id':row.get('geonameId')}
