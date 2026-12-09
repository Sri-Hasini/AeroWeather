"""Bounded native Gemini function-calling loop; no OpenAI API or billing needed."""
import json
import os
import re
import requests

BASE = 'https://generativelanguage.googleapis.com/v1beta/models/'


def model_name():
    name = os.getenv('GEMINI_MODEL', 'gemini-3.1-flash-lite').strip()
    if not re.fullmatch(r'gemini-[A-Za-z0-9._-]+', name):
        raise ValueError('Invalid GEMINI_MODEL.')
    return name


def generate(payload, timeout=60):
    key = os.getenv('GEMINI_API_KEY', '').strip()
    if not key or key.startswith('your_'):
        raise ValueError('Configure GEMINI_API_KEY in .env.')
    try:
        response = requests.post(BASE + model_name() + ':generateContent',
                             headers={'x-goog-api-key': key}, json=payload, timeout=timeout)
    except requests.Timeout:
        raise RuntimeError("Gemini request timed out.") from None
    except requests.RequestException:
        raise RuntimeError("Gemini network connection failed.") from None
    if response.status_code != 200:
        # Do not print provider errors that may contain sensitive data.
        raise RuntimeError({400:'Gemini HTTP 400: request or API key rejected.',401:'Gemini HTTP 401: authentication failed.',403:'Gemini HTTP 403: key or project access denied.',404:'Gemini HTTP 404: configured model unavailable.',429:'Gemini HTTP 429: API rate limit or quota exhausted.',503:'Gemini HTTP 503: service temporarily overloaded.'}.get(response.status_code, f'Gemini HTTP {response.status_code}: request failed.'))
    candidates = response.json().get('candidates', [])
    content = candidates[0].get('content', {}) if candidates else {}
    if not content.get('parts'):
        raise RuntimeError('Gemini returned no usable content.')
    return content


def run_tools(instructions, question, tools, history=None, max_turns=8):
    declarations = []
    for name, (_, description, properties) in tools.items():
        declaration = {'name': name, 'description': description}
        if properties:
            declaration['parameters'] = {'type': 'OBJECT', 'properties': properties}
        declarations.append(declaration)
    contents = []
    for msg in list(history or [])[-8:]:
        if msg.get('role') in ('user', 'assistant') and isinstance(msg.get('content'), str):
            contents.append({'role': 'model' if msg['role'] == 'assistant' else 'user',
                             'parts': [{'text': msg['content']}]})
    contents.append({'role': 'user', 'parts': [{'text': question}]})
    executed = False
    for _ in range(max_turns):
        content = generate({'systemInstruction': {'parts': [{'text': instructions}]},
                            'contents': contents,
                            'tools': [{'functionDeclarations': declarations}],
                            'toolConfig': {'functionCallingConfig': {'mode': 'AUTO' if executed else 'ANY'}}})
        # Preserve the entire model content including opaque thought signatures.
        contents.append(content)
        calls = [p['functionCall'] for p in content['parts'] if 'functionCall' in p]
        if not calls:
            text = '\n'.join(p['text'] for p in content['parts'] if p.get('text') and not p.get('thought')).strip()
            if not executed or not text:
                raise RuntimeError('No verified tool-based response was produced.')
            return text
        results = []
        for call in calls:
            name = call.get('name')
            if name not in tools:
                raise RuntimeError('Unexpected tool requested.')
            fn, _, properties = tools[name]
            args = call.get('args', {})
            if not isinstance(args, dict) or not set(args).issubset(properties):
                raise RuntimeError('Invalid tool arguments.')
            if 'hours' in args:
                h = args['hours']
                if isinstance(h, bool) or not isinstance(h, (int, float)) or int(h) != h:
                    raise RuntimeError('Invalid forecast hours.')
                args = {**args, 'hours': int(h)}
            raw = fn(**args)
            result = {'name': name, 'response': {'result': json.loads(raw)}}
            if call.get('id'):
                result['id'] = call['id']
            results.append({'functionResponse': result})
            executed = True
        contents.append({'role': 'user', 'parts': results})
    raise RuntimeError('Gemini exceeded the tool-call limit.')
