# thin wrapper so the rest of the code doesn't care where the model runs
#   ollama (default): open-weight Mistral model on the local box / Kaggle GPU, nothing leaves the machine
#   api: Mistral's hosted API, key read from env or .env (MODEL_BACKEND=api)
import json, os, time
from pathlib import Path
import requests

BACKEND = os.environ.get('MODEL_BACKEND', 'ollama')
OLLAMA = os.environ.get('OLLAMA_URL', 'http://localhost:11434')
CTX = int(os.environ.get('NUM_CTX', '32768'))


def _key():
    if 'MISTRAL_API_KEY' in os.environ:
        return os.environ['MISTRAL_API_KEY']
    for line in (Path(__file__).resolve().parent.parent / '.env').read_text().splitlines():
        if line.startswith('MISTRAL_API_KEY='):
            return line.split('=', 1)[1].strip()
    raise RuntimeError('MISTRAL_API_KEY not set')


def _parse(content):
    content = content.strip()
    if content.startswith('```'):
        content = content.split('\n', 1)[1].rsplit('```', 1)[0]
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        # keep the broken output around so I can look at it later
        Path('raw_fail.txt').open('a').write('\n\n=====\n' + content)
        # usually it's just cut off at num_predict, json_repair closes the brackets
        from json_repair import repair_json
        fixed = repair_json(content, return_objects=True)
        if isinstance(fixed, dict) and fixed:
            print('  (repaired truncated JSON)')
            return fixed
        raise


def chat(model, messages, json_mode=True, temperature=0.2, max_tokens=6000, retries=4):
    if BACKEND == 'ollama':
        body = {'model': model, 'messages': messages, 'stream': False,
                'options': {'temperature': temperature, 'num_ctx': CTX, 'num_predict': max_tokens}}
        if json_mode:
            body['format'] = 'json'
        for i in range(retries):
            try:
                r = requests.post(f'{OLLAMA}/api/chat', json=body, timeout=3600)
                r.raise_for_status()
                d = r.json()
                usage = {'prompt_tokens': d.get('prompt_eval_count', 0), 'completion_tokens': d.get('eval_count', 0),
                         'seconds': round(d.get('total_duration', 0) / 1e9, 1)}
                content = d['message']['content']
                return (_parse(content) if json_mode else content), usage
            except (json.JSONDecodeError, requests.RequestException) as e:
                print(f'  retry {i + 1} ({type(e).__name__})')
                time.sleep(3)
        raise RuntimeError('ollama call failed after retries')

    # hosted API
    body = {'model': model, 'messages': messages, 'temperature': temperature, 'max_tokens': max_tokens}
    if json_mode:
        body['response_format'] = {'type': 'json_object'}
    for i in range(retries):
        r = requests.post('https://api.mistral.ai/v1/chat/completions',
                          headers={'Authorization': f'Bearer {_key()}'}, json=body, timeout=300)
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(5 * (i + 1))  # rate limited / server error, back off
            continue
        r.raise_for_status()
        d = r.json()
        content = d['choices'][0]['message']['content']
        return (_parse(content) if json_mode else content), d.get('usage', {})
    r.raise_for_status()
