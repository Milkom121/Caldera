"""Piccola interfaccia locale per l'installazione Windows di Basalt 0.10.0."""
from pathlib import Path
import os, sys, json, _thread, threading, time, subprocess, webbrowser, urllib.request, socket, ctypes
root = Path(__file__).resolve().parent
os.chdir(root)
sys.path.insert(0,str(root))
port = 8088
addr = f"127.0.0.1:{port}"
url = "http://" + addr
log = root / 'avvio.log'

def fail(text):
    ctypes.windll.user32.MessageBoxW(None, text, 'Caldera', 16)
    raise SystemExit(1)

def ready():
    try:
        with urllib.request.urlopen(url+'/italiano/ping',timeout=1) as r:
            return r.read(32)==b'basalt-local-it'
    except Exception:
        return False

def launch():
    if not ready():
        for attempt in range(25):
            with socket.socket() as test:
                try:
                    test.bind(('127.0.0.1',port))
                    break
                except OSError:
                    if ready():
                        if '--senza-browser' not in sys.argv: os.startfile(url+'/italiano')
                        return
                    time.sleep(.5)
        else: fail('Porta 8088 occupata. Attendi qualche secondo e riapri Caldera.')
        if not (root/'chat.json').exists():
            fail('La configurazione dei modelli non è ancora pronta.')
        with log.open('wb') as out:
            p=subprocess.Popen([str(root/'.venv/Scripts/python.exe'),'-u','-X','utf8',str(root/'basalt_it.py'),'--server'],
                cwd=root,stdin=subprocess.DEVNULL,stdout=out,stderr=out,creationflags=subprocess.CREATE_NO_WINDOW)
        for i in range(120):
            time.sleep(.25)
            if ready(): break
            if p.poll() is not None:fail('Avvio non riuscito. Consulta '+str(log))
        else:fail('Caldera sta impiegando più tempo del previsto. Consulta '+str(log))
    if '--senza-browser' not in sys.argv:
        os.startfile(url+'/italiano')

def run():
    # Usa le librerie FFmpeg presenti sul PC soltanto in questo processo.
    obs = Path(os.environ['ProgramFiles'])/'obs-studio'/'bin'/'64bit'
    if (obs/'avformat-61.dll').is_file():
        os.environ['PATH'] += os.pathsep+str(obs)
    from serve import handler, server
    import psutil, basalt_studio, caldera_voice
    import basalt_agent
    from serve.engine.errors import EngineStartError
    from caldera_tuning import tuned_engine, resources
    server.ProcessEngine=tuned_engine(server.ProcessEngine,EngineStartError,resources)
    basalt_agent.PORT=port
    basalt_studio.init(port)
    original=handler.make_handler
    def italian(router):
        class Local(original(router)):
            def do_GET(self):
                path=self.path.split('?')[0]
                if path not in ('/italiano','/italiano/ping','/italiano/memoria'):
                    return super().do_GET()
                if self.headers.get('Host')!=addr: return self.send_error(403)
                if path.endswith('/memoria'):
                    return self._json(200,{'ram':round(psutil.virtual_memory().available/2**30,1)})
                body=b'basalt-local-it' if path.endswith('/ping') else (root/'chat-it.html').read_bytes()
                self.send_response(200)
                self.send_header('Content-Type','text/html; charset=utf-8')
                self.send_header('Content-Length',str(len(body)))
                self.send_header('Cache-Control','no-store')
                self.send_header('X-Frame-Options','DENY')
                self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'none'")
                self.end_headers()
                self.wfile.write(body)
            def do_POST(self):
                if self.path=='/italiano/voice':return caldera_voice.handle(self,addr)
                if self.path=='/italiano/agent':return basalt_agent.handle(self)
                if self.path=='/italiano/studio': return basalt_studio.handle(self)
                if self.path!='/italiano/esci': return super().do_POST()
                if self.headers.get('Host')!=addr or self.headers.get('Origin')!=url or self.headers.get('X-Basalt-Local')!='1':
                    return self.send_error(403)
                if not self._own_page('stop') or not self._authorized():return
                self._json(200,{'ok':True})
                threading.Timer(.3,_thread.interrupt_main).start()
        return Local
    handler.make_handler=italian
    sys.argv=['serve.server','--config',str(basalt_studio.startup_config()),'--engine-bin',str(root/'bin/basalt.exe')]
    try:return server.main()
    finally:basalt_agent.AGENT.close()

if __name__=='__main__':
    if '--server' in sys.argv: sys.exit(run())
    launch()
