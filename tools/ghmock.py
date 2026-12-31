# Minimal stand-in for the GitHub REST endpoints ghstore.js uses, for local testing only.
# usage: py -3 -I ghmock.py PORT SEED_DIR
import sys, os, json, base64, hashlib, re
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

PORT = int(sys.argv[1]); SEED = sys.argv[2]
TOKEN = 'Bearer test-token'
files = {}   # name -> bytes
blobs = {}   # sha -> bytes
log = []
pulls = {}   # name -> bytes: the pulls branch, filled by a pretend pull (see /dispatches)
PULL = sys.argv[3] if len(sys.argv) > 3 else ''   # a real result file to answer pulls with
MODE = {'mode': 'ok'}   # GET /__mode/ok|error|slow|never

def pretend_pull(req):
    """Plays a pull back in a few seconds: progress, then the rows asked for out of PULL."""
    import time
    pid = req['id']; st = {'id': pid, 'state': 'running', 'status': 'Opening 2kratings', 'count': 0, 'fails': 0, 'prog': 0, 'log': ['Starting Chrome']}
    def put(**k):
        st.update(k, seen=int(time.time() * 1000)); pulls[pid + '.status.json'] = json.dumps(st).encode()
    if MODE['mode'] == 'never': return
    time.sleep(3); put()
    j = json.load(open(PULL, encoding='utf-8')); teams = [t for t in req.get('teams', '').split(',') if t]; ps = [p for p in req.get('players', '').split(',') if p]
    rows = [dict(p) for p in j['players'] if (not teams or p['team'] in teams) and (not ps or p['url'].rsplit('/', 1)[-1] in ps)]
    got = {p['url'].rsplit('/', 1)[-1] for p in rows}; failed = [{'url': 'https://www.2kratings.com/' + x, 'slug': x, 'error': 'The page answered 404'} for x in ps if x not in got]
    steps = 40 if MODE['mode'] == 'slow' else 4
    for i in range(steps):
        time.sleep(1.5); put(status='Team %d of %d' % (i + 1, steps), team='utah-jazz', i=i + 1, n=steps, prog=i / steps, count=len(rows) * i // steps, detail='Lauri Markkanen 83')
        if MODE['mode'] == 'error' and i == 2: return put(state='error', error='2kratings asked for a bot check, so the pull stopped.')
    if MODE['mode'] == 'patchy': rows = rows[:300]; failed = [{'url': 'https://www.2kratings.com/x%d' % k, 'error': 'The page answered 500'} for k in range(120)]
    pulls[pid + '.json'] = json.dumps(dict(j, players=rows, failed=failed)).encode(); put(state='done', status='Done', prog=1, count=len(rows), fails=len(failed))


def gitsha(b):
    return hashlib.sha1(b'blob %d\0' % len(b) + b).hexdigest()

def store(name, b):
    files[name] = b; blobs[gitsha(b)] = b

for n in os.listdir(SEED):
    if n.endswith('.json'):
        store(n, open(os.path.join(SEED, n), 'rb').read())

class H(BaseHTTPRequestHandler):
    def cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Headers', 'Authorization, Content-Type, Accept, X-GitHub-Api-Version')
        self.send_header('Access-Control-Allow-Methods', 'GET, PUT, POST, OPTIONS')
    def out(self, code, obj=None, raw=None):
        body = raw if raw is not None else json.dumps(obj).encode()
        self.send_response(code); self.cors()
        self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
    def do_OPTIONS(self):
        self.send_response(204); self.cors(); self.end_headers()
    def auth(self):
        if self.headers.get('Authorization') != TOKEN:
            self.out(401, {'message': 'Bad credentials'}); return False
        return True
    def do_GET(self):
        p = self.path.split('?')[0]
        if p == '/__state':
            return self.out(200, {'files': {k: gitsha(v) for k, v in files.items()}, 'log': log})
        if p.startswith('/__mode/'):
            MODE['mode'] = p[8:]; return self.out(200, MODE)
        if p.startswith('/__file/'):
            return self.out(200, raw=files.get(p[8:], b'null'))
        if not self.auth(): return
        m = re.match(r'^/repos/([^/]+)/([^/]+)(/.*)?$', p)
        if not m: return self.out(404, {'message': 'Not Found'})
        rest = m.group(3) or ''
        if rest == '': return self.out(200, {'full_name': m.group(1) + '/' + m.group(2), 'permissions': {'push': True}})
        if rest == '/contents/data':
            return self.out(200, [{'name': n, 'sha': gitsha(b), 'type': 'file', 'size': len(b)} for n, b in files.items()])
        mp = re.match(r'^/contents/([\w.-]+)$', rest)
        if mp and 'ref=pulls' in self.path:
            b = pulls.get(mp.group(1))
            return self.out(200, raw=b) if b is not None else self.out(404, {'message': 'Not Found'})
        mb = re.match(r'^/git/blobs/([0-9a-f]{40})$', rest)
        if mb:
            b = blobs.get(mb.group(1))
            return self.out(200, raw=b) if b is not None else self.out(404, {'message': 'Not Found'})
        self.out(404, {'message': 'Not Found'})
    def body(self):
        n = int(self.headers.get('Content-Length') or 0); return self.rfile.read(n)
    def do_POST(self):
        p = self.path
        if p.startswith('/__set/'):   # simulate a save from another device
            store(p[7:], self.body()); log.append(('other-device', p[7:])); return self.out(200, {'ok': True})
        if re.match(r'^/repos/[^/]+/[^/]+/dispatches$', p):
            if not self.auth(): return
            j = json.loads(self.body()); log.append(('dispatch', j)); import threading
            threading.Thread(target=pretend_pull, args=(j['client_payload'],), daemon=True).start()
            self.send_response(204); self.cors(); self.end_headers(); return
        self.out(404, {'message': 'Not Found'})
    def do_PUT(self):
        if not self.auth(): return
        m = re.match(r'^/repos/[^/]+/[^/]+/contents/data/([^/]+)$', self.path)
        if not m: return self.out(404, {'message': 'Not Found'})
        name = m.group(1); j = json.loads(self.body())
        cur = files.get(name)
        if cur is not None and 'sha' not in j: return self.out(422, {'message': '"sha" wasn\'t supplied.'})
        if cur is not None and j['sha'] != gitsha(cur): return self.out(409, {'message': 'does not match'})
        b = base64.b64decode(j['content']); store(name, b); log.append(('put', name, j['message']))
        self.out(200, {'content': {'name': name, 'sha': gitsha(b)}, 'commit': {'sha': 'x'}})

ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()
