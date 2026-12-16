"""Local-only Caldera MCP tools. A capability URL lives for one turn."""
import difflib,hashlib,http.client,http.server,os,secrets,threading,uuid,tempfile,json,stat
from pathlib import Path
import basalt_agent as app

def tools(build):
    def spec(name,description,**fields):
        schema=dict(type='object',properties={k:dict(type='string',description=v) for k,v in fields.items()},required=list(fields),additionalProperties=False)
        return dict(name=name,description=description,inputSchema=schema,annotations=dict(readOnlyHint=name!='edit_file',openWorldHint=False))
    result=[spec('list_files','List files in a project directory.',path='Relative path, use . for root.'),
            spec('read_file','Read a UTF-8 text file.',path='Relative file path')]
    if build:result.append(spec('edit_file','Replace one exact match in a text file after user approval. For a new file use an empty old_text.',path='Relative file path',old_text='Exact original text',new_text='Replacement text'))
    return result

def checkpath(root,name):
    if not isinstance(name,str) or not name or len(name)>360:raise ValueError('Percorso mancante o troppo lungo.')
    path=Path(name)
    if path.anchor or ':' in name or '\0' in name or any(ord(v)<32 for v in name):raise ValueError('Usa un percorso relativo.')
    if app.target(str(root))!=root:raise ValueError('Cartella non disponibile.')
    p=root
    for bit in path.parts:
        p=p/bit
        if bit.startswith('.') or bit.endswith((' ','.')) or bit.lower().endswith(('.key','.pem','.pfx','.p12','.env','.kdbx')) or p.is_reserved() or p.is_symlink() or p.is_junction():
            raise ValueError('Percorso riservato o collegamento.')
        if p.exists():
            st=p.stat()
            if st.st_file_attributes & (stat.FILE_ATTRIBUTE_REPARSE_POINT|stat.FILE_ATTRIBUTE_HIDDEN) or (p.is_file() and st.st_nlink!=1):
                raise ValueError('File riservato o collegamento.')
    if not p.resolve().is_relative_to(root):raise ValueError('Percorso esterno.')
    return p

def readbytes(p):
    if not p.exists():return None
    if not p.is_file() or p.stat().st_size>512*1024:raise ValueError('Scegli un file di testo fino a 512 KB.')
    with p.open('rb') as f:raw=f.read(512*1024+1)
    if b'\0' in raw or len(raw)>512*1024:raise ValueError('File non supportato.')
    return raw

def execute(agent,tool,args,key):
    project=agent.directory
    name=args.get('path')
    p=checkpath(project,name)
    if tool=='list_files':
        entries=[]
        for item in p.iterdir():
            if item.name in ('node_modules','__pycache__'):continue
            try:checkpath(project,str(item.relative_to(project)))
            except (ValueError,OSError):continue
            entries.append(item.name+('/' if item.is_dir() else ''))
            if len(entries)>=250:break
        return '\n'.join(sorted(entries))[:13000] or '(cartella vuota)'
    raw=readbytes(p)
    text=(raw or b'').decode('utf-8-sig')
    if tool=='read_file':
        if raw is None:raise ValueError('File non trovato.')
        return text[:20000]+('\n[lettura parziale]' if len(text)>20000 else '')
    if tool!='edit_file' or not agent.build:raise ValueError('Operazione non consentita.')
    old,new=args['old_text'],args['new_text']
    if not isinstance(old,str) or not isinstance(new,str) or old==new or len(old)+len(new)>48000:raise ValueError('Modifica non valida o troppo estesa.')
    if not old and raw is not None:raise ValueError('Il file esiste già. Specifica old_text.')
    if old and (raw is None or text.count(old)!=1):raise ValueError('Il testo deve corrispondere una sola volta.')
    updated=text.replace(old,new,1) if old else new
    diff=''.join(difflib.unified_diff(text.splitlines(True),updated.splitlines(True),fromfile='prima',tofile='dopo',n=3))
    if not text.endswith('\n') or not updated.endswith('\n'):
        diff='\n'.join(difflib.unified_diff(text.split('\n'),updated.split('\n'),fromfile='prima',tofile='dopo',lineterm=''))
    if len(diff)>65000:raise ValueError('Anteprima troppo estesa. Prova una modifica più piccola.')
    event=threading.Event()
    q=dict(id=key,name='Edit',patterns=[],metadata=dict(filepath=str(p),diff=diff))
    with app.LOCK:
        if agent.stopped or not agent.proc:raise ValueError('Sessione conclusa.')
        agent.pending[key]=(q,event)
    event.wait(300)
    with app.LOCK:
        agent.pending.pop(key,None)
        if agent.stopped or not getattr(event,'approved',False) or not agent.proc or agent.proc.poll() is not None:raise ValueError('Modifica rifiutata o scaduta.')
        if checkpath(project,name)!=p or readbytes(p)!=raw:raise ValueError('Il file è cambiato. Rileggilo prima di modificare.')
        data=(b'\xef\xbb\xbf' if raw and raw.startswith(b'\xef\xbb\xbf') else b'')+updated.encode('utf8')
        if len(data)>524288:raise ValueError('File troppo grande.')
        with tempfile.NamedTemporaryFile(dir=p.parent,prefix='.caldera-',delete=False) as f:
            tmp=Path(f.name)
            f.write(data)
        try:
            if raw is None:os.rename(tmp,p)
            else:os.replace(tmp,p)
        finally:tmp.unlink(missing_ok=True)
    return 'Modifica applicata.'

def listener(agent,port):
    token='/'+secrets.token_urlsafe(32)
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def do_GET(self):self.send_error(405)
        def output(self,obj,status=200):
            body=json.dumps(obj,ensure_ascii=False).encode() if obj is not None else b''
            self.send_response(status);self.send_header('Content-type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        def do_POST(self):
            if self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}' or self.headers.get('Origin') or agent.stopped:return self.send_error(403)
            try:
                length=int(self.headers.get('Content-Length','0'))
                if length<1 or length>8*1024*1024:return self.send_error(413)
                d=json.loads(self.rfile.read(length))
                if self.path==token+'/v1/responses' and agent.name=='codex':return self.forward(d)
                if self.path!=token+'/mcp':return self.send_error(404)
                if 'id' not in d:return self.output(None,202)
                m=d['method'];params=d.get('params',{})
                if m=='initialize':result=dict(protocolVersion=params['protocolVersion'],capabilities=dict(tools={}),serverInfo=dict(name='caldera',version='1.0'))
                elif m=='tools/list':result=dict(tools=tools(agent.build))
                elif m=='resources/list':result=dict(resources=[])
                elif m=='prompts/list':result=dict(prompts=[])
                elif m=='tools/call':result=self.run_tool(params)
                elif m=='ping':result={}
                else:return self.output(dict(jsonrpc='2.0',id=d['id'],error=dict(code=-32601,message='Unsupported method')))
                self.output(dict(jsonrpc='2.0',id=d['id'],result=result))
            except (OSError,ValueError,TypeError,KeyError,http.client.HTTPException):
                try:self.send_error(400)
                except OSError:pass
        def run_tool(self,params):
            tool=params['name'];args=params.get('arguments',{});key=uuid.uuid4().hex
            if tool not in {i['name'] for i in tools(agent.build)}:return dict(isError=True,content=[dict(type='text',text='Operazione non prevista.')])
            part=dict(id=key,kind='tool',tool={'read_file':'Lettura','list_files':'Cartella','edit_file':'Modifica'}[tool],summary=str(args.get('path',''))[:300],status='running',output='')
            with app.LOCK:agent.parts.append(part)
            try:out=execute(agent,tool,args,key);error=False
            except Exception as exc:out=str(exc)[:500];error=True
            with app.LOCK:part.update(status='error' if error else 'completed',output=out[:6000])
            return dict(isError=error,content=[dict(type='text',text=out)])
        def forward(self,d):
            # Responses API: expose only the local project tools to the model.
            d['tools']=[t for t in d.get('tools',[]) if t.get('name')=='mcp__caldera' or t.get('name','').startswith('mcp__caldera__')]
            d['model']=agent.model
            conn=http.client.HTTPConnection('127.0.0.1',port,timeout=420)
            try:
                conn.request('POST','/v1/responses',json.dumps(d).encode(),{'Content-Type':'application/json'})
                r=conn.getresponse();self.send_response(r.status);self.send_header('Content-Type',r.headers['Content-Type']);self.end_headers()
                while not agent.stopped:
                    chunk=r.read1(65536)
                    if not chunk:break
                    self.wfile.write(chunk)
            finally:conn.close()
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,args=(.1,),daemon=True).start()
    return server,'http://127.0.0.1:'+str(server.server_port)+token
