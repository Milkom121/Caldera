"""Local Whisper4Windows bridge. The recorder stays in Whisper4Windows."""
import atexit
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time

import psutil
import caldera_whisper_models as hub

CACHE = Path(os.environ['APPDATA']) / 'Whisper4Windows/models'
COHERE = 'cohere-transcribe-2.0'
COHERE_BYTES = 1404711296
PREFS = CACHE.parents[1] / 'com.whisper4windows.dev/settings.json'
EXE = Path(os.environ['LOCALAPPDATA']) / 'Whisper4Windows/whisper-backend.exe'
VRAM = {'tiny':500, 'base':700, 'small':1500, 'medium':3500, 'large-v2':6000,
        'large-v3':6500, 'large-v3-turbo':4000}
LOCK = threading.RLock()
owner = None
last_seen = 0
started = 0
worker = None
watchdog = None


def request(path, data=None, timeout=4):
    conn = http.client.HTTPConnection('127.0.0.1', 8000, timeout=timeout)
    try:
        conn.request('GET' if data is None else 'POST', path,
                     None if data is None else json.dumps(data).encode(),
                     {'Content-Type':'application/json'})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError('Whisper4Windows non ha accettato la richiesta.')
        result = json.loads(response.read(1 << 20))
        if not isinstance(result, dict):
            raise ValueError('Risposta inattesa dal servizio vocale.')
        return result
    finally:
        conn.close()


def health(launch=False):
    global worker
    try:
        identity = request('/', timeout=2)
    except ConnectionRefusedError:
        if not launch or not EXE.is_file():
            raise ValueError('Avvia Whisper4Windows e riprova.') from None
        if worker is None or worker.poll() is not None:
            worker = subprocess.Popen([str(EXE)], cwd=EXE.parent, creationflags=subprocess.CREATE_NO_WINDOW,
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      env=dict(os.environ, HF_HUB_OFFLINE='1'))
        for _ in range(60):
            time.sleep(.25)
            try:
                identity = request('/', timeout=2)
                break
            except ConnectionRefusedError:
                continue
        else:
            raise ValueError('Whisper4Windows non si è avviato. Aprilo da Start e riprova.')
    if identity.get('app') != 'Whisper4Windows Backend':
        raise ValueError('La porta 8000 è occupata da un altro servizio.')
    return dict(request('/health'),extra=identity.get('additional_models',[]))


def installed():
    models = [model for model in VRAM if hub.local(CACHE, model)]
    try:
        if (CACHE/'cohere'/(COHERE+'-Q4_K_M.gguf')).stat().st_size==COHERE_BYTES:
            models.append(COHERE)
    except OSError:
        pass
    return models


def options():
    try:
        prefs = json.loads(PREFS.read_text('utf-8-sig'))
    except (ValueError,OSError):
        prefs = {}
    if not isinstance(prefs,dict):
        prefs = {}
    defaults = dict(model=prefs.get('selected_model','large-v3-turbo'),
                    language=prefs.get('selected_language') or 'it',
                    mode=prefs.get('transcription_mode','quality'),
                    punctuation=bool(prefs.get('enhanced_punctuation',True)),
                    mic=prefs.get('selected_microphone'),device='auto')
    result = dict(models=installed(),defaults=defaults,inputs=[],online=False,installed=EXE.is_file())
    try:
        status = health()
        if COHERE in result['models'] and COHERE not in status['extra']:
            result['models'].remove(COHERE)
        result.update(online=True,model=status.get('model'),device=status.get('backend'))
        result['inputs'] = request('/devices').get('inputs',[])
    except (OSError,ValueError,http.client.HTTPException):
        pass
    return result


def choose_device(model, choice, status):
    if choice != 'auto':
        return choice
    # Keep the warm engine when possible. Leave headroom for the LLM on the same GPU.
    warm = status.get('model') == model and status.get('backend') == 'cuda'
    try:
        out = subprocess.check_output(['nvidia-smi','-i','0','--query-gpu=memory.free',
                                       '--format=csv,noheader,nounits'],text=True,timeout=2,
                                      creationflags=subprocess.CREATE_NO_WINDOW,stderr=subprocess.DEVNULL)
        free = int(out.strip())
    except (OSError,ValueError,subprocess.SubprocessError):
        return 'auto' if warm else 'cpu'
    if warm and free >= 1024:
        return 'auto'
    return 'auto' if free >= VRAM[model]+1024 else 'cpu'


def params(data,status):
    model = data.get('model')
    if model not in installed():
        raise ValueError('Scegli un modello già scaricato in Whisper4Windows.')
    lang,mode,choice = (data.get(key) for key in ('language','mode','device'))
    if model=='large-v3-turbo' and lang=='en':
        raise ValueError('Per tradurre in inglese scegli un modello diverso da Turbo. Per dettare in inglese usa Rilevamento automatico.')
    if (lang not in ('auto','it','en','fr','de','es','pt','nl','pl','ru','zh','ja','ko')
        or mode not in ('fast','balanced','quality') or choice not in ('cpu','auto','cuda')):
        raise ValueError('Controlla le impostazioni della dettatura.')
    mic = data.get('mic')
    if mic is not None and (type(mic) is not int or mic not in [i['id'] for i in request('/devices')['inputs']]):
        raise ValueError('Microfono non disponibile. Scegli un altro ingresso nelle impostazioni.')
    prompt = data.get('context','')
    if not isinstance(prompt,str) or len(prompt)>400:
        raise ValueError('Il vocabolario può contenere fino a 400 caratteri.')
    if model==COHERE:
        if COHERE not in status.get('extra',[]):
            raise ValueError('Riavvia Whisper4Windows per attivare il motore Cohere.')
        if lang=='ru':
            raise ValueError('Per la dettatura in russo scegli un modello Whisper.')
        if status.get('model')!=model and psutil.virtual_memory().available < 2304*2**20:
            raise ValueError('RAM insufficiente per Cohere. Libera memoria oppure scegli Small.')
        return dict(model_size=model,language=lang,device='auto',device_index=mic,
                    transcription_mode='quality',enhanced_punctuation=False,context_prompt=None)
    device = choose_device(model, choice, status)
    warm_cpu = status.get('model')==model and status.get('backend')=='cpu'
    if device=='cpu' and not warm_cpu and psutil.virtual_memory().available < (VRAM[model]+512)*2**20:
        raise ValueError('RAM libera insufficiente. Scegli un modello più piccolo o libera memoria.')
    return dict(model_size=model,language=lang,device=device,device_index=mic,transcription_mode=mode,
                enhanced_punctuation=not prompt.strip() and data.get('punctuation') is not False,
                context_prompt=prompt.strip() or None)


def active_model(status):
    return dict(model=status.get('model','not_loaded'), device=status.get('backend'),
                recording=bool(status.get('recording')), online=True)


def activate(data):
    # The recorder and the native app share one engine. The backend serializes
    # /load_model with /start and /stop, and unloads the old weights first.
    with LOCK:
        if owner:
            raise ValueError('Termina la dettatura prima di cambiare modello.')
        status = health(launch=True)
        if status.get('recording') is not False:
            raise ValueError('Whisper4Windows sta registrando. Termina la dettatura e riprova.')
        model = data.get('model')
        args = params(dict(model=model,device=data.get('device','auto'),
                           language='auto',mode='quality'),status)
        if request('/model/status').get('is_loading'):
            raise ValueError('Whisper4Windows sta caricando un modello. Attendi e riprova.')
        result = request('/load_model',dict(model_size=model,device=args['device']),timeout=120)
        actual = health()
        if (result.get('status')!='success' or actual.get('model')!=model
            or actual.get('backend') not in ('cpu','cuda')
            or (model==COHERE and actual['backend']!='cpu')):
            raise ValueError('Cambio non confermato da Whisper4Windows. Riprova con Salva.')
        return active_model(actual)


def arm():
    global watchdog
    watchdog = threading.Timer(3, guard)
    watchdog.daemon = True
    watchdog.start()


def guard():
    with LOCK:
        if not owner:
            return
        if time.monotonic()-last_seen>15 or time.monotonic()-started>605:
            try:
                end('cancel')
                return
            except Exception:
                pass
        arm()


def clear():
    global owner
    owner = None
    if watchdog:
        watchdog.cancel()


def end(action):
    # This Whisper4Windows build rotates five queued chunks on every /audio_level.
    if not request('/health').get('recording'):
        clear()
        raise ValueError('La registrazione è già terminata.')
    result = request('/'+action,{},timeout=330 if action=='stop' else 8)
    clear()
    if result.get('status')!='success':
        raise ValueError('Whisper4Windows non ha completato la dettatura. Prova con Small o CPU.')
    return {'text':result.get('text','').strip() if action=='stop' else ''}


@atexit.register
def cleanup():
    with LOCK:
        if owner:
            try:
                end('cancel')
            except Exception:
                pass


def route(data):
    global owner,last_seen,started
    action = data.get('action')
    if action=='options':
        return options()
    if action=='activate':
        return activate(data)
    if action=='current':
        return active_model(health())
    if action=='modelCatalog':
        return dict(hub.route(CACHE,data),cohereBytes=COHERE_BYTES if COHERE in installed() else 0)
    if action in ('modelInstall','modelStatus','modelCancel'):
        return hub.route(CACHE, data)
    token = data.get('token')
    if not isinstance(token,str) or not re.fullmatch('[a-f0-9]{32}',token):
        raise ValueError('Sessione non valida.')
    with LOCK:
        if action=='start':
            if owner:
                raise ValueError('C’è già una dettatura in corso in Caldera.')
            status = health(launch=True)
            if status.get('recording') is not False:
                raise ValueError('Whisper4Windows sta già registrando. Termina prima la dettatura esterna.')
            args = params(data,status)
            result = request('/start',args,timeout=25)
            if result.get('status')!='started':
                raise ValueError('Registrazione non avviata. Controlla il microfono e le autorizzazioni di Windows.')
            owner = token
            last_seen = started = time.monotonic()
            arm()
            return dict(model=args['model_size'],device=result.get('device','auto'))
        if owner!=token:
            raise ValueError('Dettatura scaduta o già terminata.')
        if action=='level':
            result = request('/health')
            if not result.get('recording'):
                clear()
                raise ValueError('Registrazione interrotta da Whisper4Windows.')
            last_seen = time.monotonic()
            return dict(recording=True)
        if action in ('cancel','stop'):
            return end(action)
    raise ValueError('Comando vocale non valido.')


def handle(h,addr):
    if (h.client_address[0]!='127.0.0.1' or h.headers.get('Host')!=addr
        or h.headers.get('Origin')!='http://'+addr or h.headers.get('X-Basalt-Local')!='1'
        or h.headers.get('Sec-Fetch-Site','same-origin')!='same-origin'):
        return h.send_error(403)
    if not h._own_page('voice') or not h._authorized():
        return
    try:
        data=json.loads(h._body(4096))
        if not isinstance(data,dict):
            raise ValueError('Formato non valido.')
        result=route(data)
        code=200
    except Exception as exc:
        msg=str(exc) if isinstance(exc,ValueError) else 'Whisper4Windows non risponde. Controlla il servizio locale.'
        result={'error':{'message':msg[:280]}}
        code=400
    raw=json.dumps(result).encode()
    h.send_response(code)
    h.send_header('Content-Type','application/json')
    h.send_header('Cache-Control','no-store')
    h.send_header('Content-Length',str(len(raw)))
    h.end_headers()
    h.wfile.write(raw)
