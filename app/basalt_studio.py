"""Local Basalt desktop tools. Loaded only by the Italian launcher."""
import concurrent.futures, hashlib, http.client, ipaddress, json, os, re, secrets, shutil
import socket, subprocess, threading, time, urllib.request, urllib.error
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import psutil

ROOT=Path(__file__).resolve().parent
MODELS=ROOT/'models'
CONF=ROOT/'chat.json'
CACHE=ROOT/'studio-hf.json'
G=1<<30
RESERVE=8*G
LOCK=threading.RLock()
REFRESH=threading.Lock()
PACKS={}
JOB={}
PAUSE=threading.Event()
GATE=None
PORT=8088
SOURCES=set()
def sources():
    docs=ROOT/'docs/models'
    urls={m['pack'].split('.co/')[-1] for m in json.loads((docs/'models.json').read_text('utf8'))['models'] if m.get('pack')}
    for f in docs.glob('*.md'):
        urls.update(re.findall(r'huggingface.co/(florian862-art/[\w.-]+Basalt)',f.read_text('utf8')))
    return sorted(repo for repo in urls if re.fullmatch(r'(?:jesdga|florian862-art)/[\w.-]+Basalt',repo))

def write_file(path,data):
    tmp=path.with_name(path.name+'.tmp')
    with tmp.open('wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp,path)

def valid(p):
    return ((p['repo'] in SOURCES or (p.get('community') and goodname(p['repo']))) and not re.fullmatch(r'(?i)(?:con|prn|aux|nul|com\d|lpt\d)\..+',p['file']) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{1,140}\.basalt',p['file'])
        and re.fullmatch('[a-f0-9]{40}',p['revision']) and re.fullmatch('[a-f0-9]{64}',p['sha'])
        and 0<p['size']<2**42)

def discovery():
    try:
        return [p for p in json.loads((ROOT/'studio-discovery.json').read_text('utf8')) if p.get('community') and valid(p)]
    except (ValueError,OSError,KeyError,TypeError):
        return []

def init(port):
    global PORT,SOURCES,PACKS
    PORT=port
    SOURCES=sources()
    try:
        PACKS={p['sha']:p for p in json.loads(CACHE.read_text('utf8')) if valid(p)}
    except (OSError,ValueError,TypeError,KeyError): PACKS={}

    PACKS.update({p['sha']:p for p in discovery()+extra_load()})

def repo_info(repo):
    with urllib.request.urlopen('https://huggingface.co/api/models/'+repo+'?blobs=true', timeout=12) as res:
        data=json.loads(res.read(2<<20))
    rows=[]
    for f in data['siblings']:
        if not f['rfilename'].endswith('.basalt') or not f.get('lfs'): continue
        p=dict(repo=repo,file=f['rfilename'],size=int(f['size']),sha=f['lfs']['sha256'],revision=data['sha'])
        if repo not in SOURCES:p['community']=True
        if valid(p): rows.append(p)
    if not rows: raise ValueError('Nessun pacchetto disponibile')
    return rows

def refresh():
    global PACKS
    if not REFRESH.acquire(False): raise ValueError('Aggiornamento già in corso.')
    try:
        rows=[]; failed=[]
        with concurrent.futures.ThreadPoolExecutor(5) as pool:
            jobs={repo:pool.submit(repo_info,repo) for repo in SOURCES}
            for repo,job in jobs.items():
                try: rows.extend(job.result())
                except Exception:
                    failed.append(repo)
                    rows.extend(p for p in PACKS.values() if p['repo']==repo)
        if len(failed)==len(SOURCES): raise ValueError('Hugging Face non raggiungibile. Riprova più tardi.')
        with LOCK:
            write_file(CACHE,json.dumps(rows).encode())
            PACKS={p['sha']:p for p in rows+discovery()+extra_load()}
        return failed
    finally: REFRESH.release()

def hardware():
    mem=psutil.virtual_memory()
    hw=dict(gpu='GPU non rilevata',vram=0,freeGpu=0,cap='',ram=mem.total,freeRam=mem.available,disk=shutil.disk_usage(MODELS).free,reserve=RESERVE)
    try:
        s=subprocess.check_output(['nvidia-smi','-i','0','--query-gpu=name,memory.total,memory.free,compute_cap','--format=csv,noheader,nounits'],
            text=True,timeout=5,creationflags=subprocess.CREATE_NO_WINDOW,stderr=subprocess.DEVNULL)
        name,total,free,cap=map(str.strip,s.strip().split(','))
        hw.update(gpu=name,vram=int(total)<<20,freeGpu=int(free)<<20,cap=cap)
    except Exception: pass
    return hw

def fit(p,hw):
    n=p['file'].lower()
    v=hw['vram']/G
    r=hw['ram']/G
    if not v: return 'maybe','GPU non rilevata. Verifica il driver NVIDIA.'
    if hw['cap'] not in ('12.0','12.1'): return 'no','La versione installata richiede una GPU Blackwell compatibile.'
    if 'qwen3.6' in n and v<22: return 'no','Servono 21,1 GiB di sola VRAM per i pesi. Non usa la RAM per gli esperti.'
    if 'gemma-4-31b' in n and v<24: return 'no','I pesi del 31B non entrano nella VRAM disponibile su questa scheda.'
    if 'qwen3.8-27b' in n and v<18:
        if v<14.5: return 'no','Almeno 14 GiB di pesi anche disattivando la bozza.'
        return 'maybe','Margine ridotto. Senza bozza servono 14 GiB di VRAM più la cache. Contesto ridotto a 8k.'
    if 'gemma-4-12b' in n:
        if v<12: return 'no','Servono 11,5 GiB di VRAM per i pesi più la cache.'
        if v>=15.5 and r>=16: return 'yes','11,5 GiB di pesi in VRAM. Solo testo, cache FP8.'
    if 'gemma-4-26b' in n and v>=15.5 and r>=32:
        return 'yes','La guida indica una GPU da 16 GB con una parte degli esperti in RAM.'
    if 'inkling-2-mini' in n and v>=15.5 and r>=32:
        return 'yes','Pesi suddivisi tra GPU e RAM. La guida include prove con 16 GB di VRAM.'
    if 'qwen4-35b' in n and v>=15.5 and r>=32:
        if 'mxfp8' in n: return 'maybe','Variante più grande. Usa anche RAM e SSD, con possibile rallentamento.'
        return 'yes','Esperti distribuiti tra GPU e RAM. La tabella n-gram resta su SSD.'
    if 'qwen3.8-fn' in n: return 'maybe','Usa anche RAM e SSD. Il carico dipende dalla variante e dalla memoria libera.'
    if p['size']>hw['ram']+hw['vram']: return 'maybe','Supera RAM e VRAM combinate. L’eventuale uso del disco può rallentare molto il modello.'
    return 'maybe','Stima incerta. Il motore ricontrolla il pacchetto dopo il download.'

def part(p): return MODELS/('.hf-'+p['sha']+'.part')
def config(): return json.loads(CONF.read_text('utf-8-sig'))
def catalog(rows=None):
    hw=hardware()
    existing={Path(m['model']).name:m.get('alias') for m in config()['models']}
    values=[]
    for p in (rows if rows is not None else list(PACKS.values())):
        dst=MODELS/p['file']
        pending=part(p)
        done=pending.stat().st_size if pending.exists() else 0
        level,why=fit(p,hw)
        if p.get('community') and level!='no':
            level='maybe'
            why='Community · variante non verificata. '+why
        state='new'
        if dst.exists():
            if dst.stat().st_size!=p['size']: state='conflict'
            elif p['file'] in existing: state='installed'
            else: state='verify'
        elif done: state='partial'
        values.append(dict(p,level=level,why=why,state=state,alias=existing.get(p['file']),done=done,
            missing=max(0,p['size']-done+RESERVE-hw['disk']) if state in ('new','partial') else 0))
    return dict(hw=hw,rows=values,updated=int(CACHE.stat().st_mtime) if CACHE.exists() else 0)

def register(p):
    from serve import server
    old=CONF.read_bytes()
    cfg=json.loads(old)
    if any(Path(m['model']).name==p['file'] for m in cfg['models']): return
    alias=Path(p['file']).stem
    if any(m.get('alias','').lower()==alias.lower() for m in cfg['models']): raise ValueError('Nome già configurato.')
    n=alias.lower()
    entry={'alias':alias,'model':'models/'+p['file'],'gpu':'0','max-context':16384,'idle-unload':600,'fit-max-tokens':True}
    if 'gemma' in n: entry['kv']='fp8'
    elif n.startswith(('qwen','inkling')): entry['kv']='int8'
    if 'qwen3.8-27b' in n: entry.update({'spec':0,'max-context':8192,'vram-reserve-mib':512})
    if n.startswith(('qwen4','qwen3.8-fn')): entry['ple-io']='direct'
    if not n.startswith(('ernie','gemma-4-12b')): entry['vision']='dynamic'
    cfg['models'].append(entry)
    test=ROOT/'chat.studio-check.json'
    try:
        write_file(test,json.dumps(cfg,indent=2,ensure_ascii=False).encode())
        engine=str(ROOT/'bin/basalt.exe')
        args=['--config',str(test),'--engine-bin',engine]
        a,used,own,cli=server.model_settings(server.build_parser(),args)[-1]
        server.check_model(a,own,cli,used,server.engine_flags_of(engine),server.plan_of(a,own,cli))
        if CONF.read_bytes()!=old: raise ValueError('Configurazione cambiata. Ripeti la verifica.')
        write_file(ROOT/'chat.prima-download.json.bak',old)
        os.replace(test,CONF)
    finally: test.unlink(missing_ok=True)

def progress(**kw):
    with LOCK: JOB.update(kw)
def check():
    if PAUSE.is_set(): raise InterruptedError()
def remote(p,start,end):
    url='https://huggingface.co/'+p['repo']+'/resolve/'+p['revision']+'/'+p['file']
    req=urllib.request.Request(url,headers={'Range':f'bytes={start}-{end}','Accept-Encoding':'identity'})
    res=urllib.request.urlopen(req,timeout=35)
    if res.status!=206 or res.headers.get('Content-Range')!=f"bytes {start}-{end}/{p['size']}" or not res.url.startswith('https://'):
        res.close()
        raise ValueError('Risposta inattesa da Hugging Face. Download interrotto per proteggere il file.')
    return res

def worker(p):
    dest=MODELS/p['file']
    path=dest if dest.exists() else part(p)
    try:
        if path.is_symlink(): raise ValueError('Percorso non valido.')
        digest=hashlib.sha256()
        start=0
        if path.exists():
            progress(phase='Verifica del file',done=0)
            with path.open('rb') as f:
                while data:=f.read(4<<20):
                    check()
                    digest.update(data); start+=len(data); progress(done=start)
        if start>p['size'] or (path==dest and start!=p['size']): raise ValueError('Dimensione diversa. File esistente conservato.')
        if start<p['size']:
            if shutil.disk_usage(MODELS).free < p['size']-start+RESERVE: raise ValueError('Spazio insufficiente, inclusa la riserva di 8 GiB.')
            progress(phase='Download',done=start)
            with path.open('ab') as out:
                errors=0
                while start<p['size']:
                    check()
                    end=min(start+(256<<20),p['size'])-1
                    try:
                        with remote(p,start,end) as res:
                            progress(phase='Download')
                            while start<=end:
                                check()
                                if shutil.disk_usage(MODELS).free<RESERVE+(2<<20): raise ValueError('Download sospeso per mantenere 8 GiB liberi.')
                                data=res.read(min(2<<20,end-start+1))
                                if not data: raise ConnectionError('Connessione interrotta')
                                out.write(data)
                                digest.update(data); start+=len(data); progress(done=start)
                        errors=0
                    except (urllib.error.URLError,ConnectionError,TimeoutError,http.client.HTTPException):
                        errors+=1
                        if errors>3: raise ValueError('Trasferimento interrotto. Puoi riprendere il download.')
                        progress(phase='Riconnessione')
                        PAUSE.wait(errors*2)
                out.flush(); os.fsync(out.fileno())
        check()
        if digest.hexdigest()!=p['sha']: raise ValueError('SHA-256 diverso da Hugging Face. File non attivato. Elimina la copia parziale e riprova.')
        if path!=dest: path.rename(dest)
        progress(phase='Controllo del motore')
        register(p)
        progress(phase='Pronto',info='Verificato. Scegli “Spegni Caldera”, chiudi la finestra e riapri Caldera per usare il modello.')
    except InterruptedError: progress(phase='In pausa',info='Puoi riprendere dal catalogo.')
    except (Exception,SystemExit) as exc: progress(phase='Errore',info=str(exc)[:360])
    finally: progress(active=False)

def transfer(action,key):
    with LOCK:
        if action=='pause':
            PAUSE.set(); return
        if JOB.get('active'): raise ValueError('È già in corso un trasferimento.')
        p=PACKS.get(key) or BROWSED.get(key)
        if not p: raise ValueError('Aggiorna il catalogo.')
        if action=='discard':
            part(p).unlink(missing_ok=True)
            if JOB.get('sha')==key: JOB.clear()
            return
        if fit(p,hardware())[0]=='no': raise ValueError('Modello incompatibile con questa GPU.')
        if p.get('community'):remember(p)
        PAUSE.clear()
        JOB.clear()
        JOB.update(phase='Preparazione',file=p['file'],size=p['size'],sha=key,done=0,active=True)
        threading.Thread(target=worker,args=(p,),daemon=True).start()



NETWORKS=tuple(map(ipaddress.ip_network,['10.0.0.0/8','172.16.0.0/12','192.168.0.0/16']))
def private(ip):
    return any(ipaddress.ip_address(ip) in net for net in NETWORKS)
def interfaces():
    return ['127.0.0.1']+sorted(set(a.address for net,items in psutil.net_if_addrs().items() for a in items if a.family==socket.AF_INET and private(a.address)))

class Listener(ThreadingHTTPServer):
    allow_reuse_address=False
    def server_bind(self):
        if os.name=='nt': self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()
    def verify_request(self,request,addr):
        request.settimeout(20)
        return addr[0]=='127.0.0.1' or private(addr[0])

class Gateway(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def error(self,code,why):
        self.send_response(code)
        self.send_header('Content-Type','application/json')
        self.end_headers()
        self.wfile.write(json.dumps({'error':{'message':why}}).encode())
    def forward(self):
        self.close_connection=True
        srv=self.server
        key=self.headers.get('Authorization','')
        if self.headers.get('Origin') or not secrets.compare_digest(key.encode(),('Bearer '+srv.key).encode()):
            return self.error(401,'Bearer key required for native clients')
        if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length',[]))>1: return self.error(400,'Use Content-Length')
        route=self.path.split('?')[0]
        body=None
        if self.command=='POST' and route in ('/v1/chat/completions','/v1/completions','/v1/responses'):
            if self.headers.get_content_type()!='application/json': return self.error(415,'Use application/json')
            try: size=int(self.headers.get('Content-Length','0'))
            except ValueError: size=0
            if not 0<size<=24<<20: return self.error(413,'JSON body required, max 24 MiB')
            body=self.rfile.read(size)
            if len(body)!=size: return
            try: obj=json.loads(body)
            except (ValueError,RecursionError): return self.error(400,'Invalid JSON')
            if not isinstance(obj,dict): return self.error(400,'Invalid JSON')
            if srv.model and obj.get('model')!=srv.model: return self.error(403,'Model not enabled')
        elif self.command!='GET' or route!='/v1/models': return self.error(404,'Unknown API endpoint')
        if not srv.slots.acquire(False): return self.error(429,'Too many concurrent requests')
        conn=http.client.HTTPConnection('127.0.0.1',PORT,timeout=900)
        sent=False
        try:
            if srv is not GATE: return self.error(503,'Stopped')
            conn.request(self.command,route,body=body,headers={'Content-Type':'application/json','X-Forwarded-For':self.client_address[0],'Connection':'close'})
            res=conn.getresponse()
            filtered=None
            if route=='/v1/models' and srv.model and res.status==200:
                data=json.loads(res.read())
                for k in ('models','data'):
                    data[k]=[m for m in data.get(k,[]) if m['id']==srv.model]
                filtered=json.dumps(data).encode()
            self.send_response(res.status)
            self.send_header('Content-Type',res.getheader('Content-Type','application/json'))
            self.send_header('Cache-Control','no-store')
            self.send_header('Connection','close')
            self.end_headers()
            sent=True
            if filtered is not None: self.wfile.write(filtered)
            else:
                while data:=res.read1(65536):
                    self.wfile.write(data)
                    self.wfile.flush()
        except (BrokenPipeError,ConnectionResetError): pass
        except Exception:
            if not sent: self.error(502,'Basalt not available')
        finally:
            conn.close()
            srv.slots.release()
    do_GET=do_POST=forward

def settings(action,data):
    global GATE
    with LOCK:
        if action=='start':
            if GATE: raise ValueError('Ferma prima il server aggiuntivo.')
            host=data.get('host')
            port=int(data.get('port',0))
            if host not in interfaces() or not 1024<=port<=65535 or port==PORT: raise ValueError('Indirizzo o porta non validi.')
            if host!='127.0.0.1' and data.get('lan') is not True: raise ValueError('Conferma la rete privata.')
            model=data.get('model','')
            if model and model not in [m.get('alias') for m in config()['models']]: raise ValueError('Modello non configurato.')
            try: g=Listener((host,port),Gateway)
            except OSError: raise ValueError('Porta non disponibile. Prova un’altra porta.')
            g.key='bs-'+secrets.token_urlsafe(32)
            g.model=model
            g.slots=threading.BoundedSemaphore(4)
            GATE=g
            threading.Thread(target=g.serve_forever,args=(.15,),daemon=True).start()
        if action=='stop' and GATE:
            g=GATE; GATE=None
            g.shutdown();g.server_close()
        if action=='rotate' and GATE: GATE.key='bs-'+secrets.token_urlsafe(32)
        if action=='key' and GATE: return dict(key=GATE.key)
        if action=='test' and GATE:
            conn=http.client.HTTPConnection(*GATE.server_address,timeout=8)
            try:
                conn.request('GET','/v1/models',headers={'Authorization':'Bearer '+GATE.key})
                res=conn.getresponse()
                if res.status!=200: raise ValueError('Errore HTTP '+str(res.status))
                return dict(count=len(json.loads(res.read())['data']))
            finally: conn.close()
        if action=='test': raise ValueError('Server non attivo.')
        return dict(addresses=interfaces(),port=PORT,server=dict(host=GATE.server_address[0],port=GATE.server_address[1],model=GATE.model) if GATE else None)

def handle(h):
    if (h.client_address[0]!='127.0.0.1' or h.headers.get('Host')!=f'127.0.0.1:{PORT}' or
        h.headers.get('Origin')!=f'http://127.0.0.1:{PORT}' or h.headers.get('X-Basalt-Local')!='1'):
        return h.send_error(403)
    if not h._own_page('studio') or not h._authorized():return
    try:
        data=json.loads(h._body(4096))
        action=data.get('action')
        if action=='hfSearch':result={'rows':search_hub(data.get('query',''))}
        elif action=='hfRepo':result=browse_repo(data.get('repo',''))
        elif action in ('catalog','refresh'):
            failed=refresh() if action=='refresh' else []
            result=dict(catalog(),failed=failed)
        elif action in ('download','discard','pause','status'):
            if action!='status': transfer(action,data.get('sha'))
            with LOCK: result={'job':dict(JOB)}
        elif action in ('settings','start','stop','rotate','key','test'): result=settings(action,data)
        else: raise ValueError('Comando non valido.')
        code=200
    except Exception as exc:
        code=400
        result={'error':{'message':str(exc)[:280]}}
    raw=json.dumps(result).encode()
    h.send_response(code)
    h.send_header('Content-Type','application/json')
    h.send_header('Content-Length',str(len(raw)))
    h.send_header('Cache-Control','no-store')
    h.end_headers()
    h.wfile.write(raw)


import urllib.parse
EXTRA=ROOT/'studio-community.json'
BROWSED={}
SEARCH_CACHE={}
def goodname(repo):
    return isinstance(repo,str) and re.fullmatch(r'[a-zA-Z0-9][\w.-]{0,95}/[a-zA-Z0-9_][a-zA-Z0-9._-]{0,119}',repo) and '..' not in repo

def search_hub(term):
    def lookup(query):
        key=query.lower()
        cached=SEARCH_CACHE.get(key)
        if cached and time.time()-cached[0]<900:return cached[1]
        args=urllib.parse.urlencode({'search':query,'limit':500 if key=='basalt' else 300,'sort':'downloads','direction':-1,'expand[]':['downloads','siblings','gated']},doseq=True)
        with urllib.request.urlopen('https://huggingface.co/api/models?'+args,timeout=14) as res:
            data=json.loads(res.read(16<<20))
        rows=[]
        for m in data:
            if not goodname(m.get('id')):continue
            files=[f['rfilename'] for f in m.get('siblings',[])]
            packs=[f for f in files if f.endswith('.basalt')]
            kind='Basalt' if packs else 'GGUF' if any(f.lower().endswith('.gguf') for f in files) else 'Safetensors' if any(f.endswith('.safetensors') for f in files) else 'Altro'
            rows.append(dict(repo=m['id'],kind=kind,count=len(packs),downloads=m.get('downloads') or 0,gated=bool(m.get('gated'))))
        with LOCK:
            if len(SEARCH_CACHE)>32:SEARCH_CACHE.pop(next(iter(SEARCH_CACHE)))
            SEARCH_CACHE[key]=(time.time(),rows)
        return rows
    q=str(term).strip()[:100]
    if len(q)<2:return []
    words=re.findall(r'[\w]+',q.casefold().replace('_',' '))
    if not words:return []
    def match(p):return all(word in p['repo'].casefold() for word in words)
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        jobs=[pool.submit(lookup,k) for k in dict.fromkeys([q,'basalt']+([max(words,key=len)] if ' ' in q else []))]
        results={}
        ok=False
        for i,job in enumerate(jobs):
            try:rows=job.result()
            except Exception:continue
            if not i:ok=True
            for r in rows:
                if i==0 or match(r):results[r['repo']]=r
    if not ok and not results:raise ValueError('Hugging Face non raggiungibile. Puoi consultare i pacchetti del catalogo locale.')
    return sorted(results.values(),key=lambda x:(x['kind']!='Basalt',-x['downloads']))

def extra_load():
    try:return [p for p in json.loads(EXTRA.read_text('utf8')) if p.get('community') and valid(p)]
    except (OSError,ValueError,TypeError,KeyError):return []

def browse_repo(repo):
    if not goodname(repo):raise ValueError('Repository non valido.')
    try:rows=repo_info(repo)
    except Exception:raise ValueError('Non trovo pacchetti .basalt pubblici con hash SHA-256 nella radice di questo repository.')
    with LOCK:
        for p in rows:
            if p.get('community'):BROWSED[p['sha']]=p
        return dict(catalog(rows),failed=[])

def remember(p):
    rows=[v for v in extra_load() if v['sha']!=p['sha']]
    rows.append(p)
    write_file(EXTRA,json.dumps(rows).encode())
    PACKS[p['sha']]=p
