"""Exercise local speech and receipt persistence against an already running RepairSlip."""
import argparse
import http.cookiejar
import json
import uuid
from pathlib import Path
from urllib.request import Request, build_opener, HTTPCookieProcessor

EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'
FIELDS = ('device', 'problem', 'condition', 'accessories')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url', nargs='?', default='http://localhost:8000')
    parser.add_argument('--state', type=Path, help='Save a test receipt ID and browser cookie for a restart check')
    parser.add_argument('--after-restart', action='store_true')
    args = parser.parse_args()
    cookies = http.cookiejar.CookieJar()
    client = build_opener(HTTPCookieProcessor(cookies))
    def request(path, method='GET', data=None, headers=None, content_type='application/json'):
        if isinstance(data, dict): data = json.dumps(data).encode()
        req = Request(args.url.rstrip('/') + path, data=data, method=method,
                      headers={'X-RepairSlip':'1', 'Content-Type':content_type, **(headers or {})})
        with client.open(req, timeout=150) as response:
            return json.load(response)
    if args.after_restart:
        if not args.state: parser.error('--after-restart needs --state')
        state = json.loads(args.state.read_text())
        row = request('/api/receipts/'+state['id'],headers={'Cookie': state['cookie']})
        assert row['number'] == state['number']
        print('Receipt reopened after restart:', row['number']); return
    assert request('/healthz')['status'] == 'ok'
    config = request('/api/config')
    assert config['voice_ready'] and config['mode'] == 'local', config
    draft = request('/api/drafts','POST'); path = '/api/drafts/' + draft['id']
    def speak(file, target, revision):
        boundary = uuid.uuid4().hex
        parts = []
        for key, val in {'language':'en-IN','target':target,'revision':str(revision),'preview':str(target!='summary').lower()}.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{val}\r\n'.encode())
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="audio"; filename="note.ogg"\r\nContent-Type: audio/ogg\r\n\r\n'.encode())
        parts.extend([(EXAMPLES/file).read_bytes(), f'\r\n--{boundary}--\r\n'.encode()])
        return request(path+'/audio','POST',b''.join(parts),content_type='multipart/form-data; boundary='+boundary)
    draft = speak('handover.ogg','summary',0)
    values = {k:v['value'] for k,v in draft['fields'].items()}
    assert 'samsung' in values['device'].lower() and 'charg' in values['problem'].lower(), values
    assert 'scratch' in values['condition'].lower() and not values['accessories'], values
    proposal = speak('accessories.ogg','accessories',draft['revision'])
    answer = proposal['fields']['accessories']['value']
    assert 'not' in answer.lower() and 'charger' in answer.lower(), answer
    assert request(path)['fields']['accessories']['status'] == 'missing'
    values['accessories'] = answer
    draft = request(path,'PATCH',{'revision':draft['revision'],'values':values})
    key = {'Idempotency-Key':uuid.uuid4().hex}; body = {'revision':draft['revision'],'reviewed':dict.fromkeys(FIELDS,True)}
    saved = request(path+'/confirm','POST',body,key)
    assert request(path+'/confirm','POST',body,key)['id'] == saved['id']
    assert any(r['id']==saved['id'] for r in request('/api/receipts'))
    if args.state:
        args.state.write_text(json.dumps({'id':saved['id'],'number':saved['number'],'cookie':'; '.join(f'{c.name}={c.value}' for c in cookies)}))
    print('Keyless audio intake, spoken follow-up and repeat save passed:',saved['number'])


if __name__ == '__main__':
    main()
