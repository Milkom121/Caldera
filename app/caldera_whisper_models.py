"""Curated faster-whisper downloads into the cache shared with Whisper4Windows."""
from concurrent.futures import ThreadPoolExecutor
import atexit
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import threading
import time
from urllib.request import Request, urlopen

# The IDs are resolved by faster_whisper.utils.download_model in Whisper4Windows.
REPOS = {m: 'Systran/faster-whisper-' + m for m in
         ('tiny', 'base', 'small', 'medium', 'large-v2', 'large-v3')}
REPOS['large-v3-turbo'] = 'mobiuslabsgmbh/faster-whisper-large-v3-turbo'
INDEX = Path(__file__).with_name('studio-voice-hub.json')
CATALOG_LOCK = threading.Lock()
JOB_LOCK = threading.RLock()
JOB = {'active': False}
CANCEL = threading.Event()
WORKER = None


@atexit.register
def shutdown():
    CANCEL.set()
    if WORKER and WORKER.is_alive():
        WORKER.join(timeout=20)


def filenames(model):
    extra = ('preprocessor_config.json', 'vocabulary.json') if model.startswith('large-v3') else ('vocabulary.txt',)
    return ('config.json', 'tokenizer.json', *extra, 'model.bin')


def folder(cache, model):
    return cache / ('models--' + REPOS[model].replace('/', '--'))


def revision(root):
    try:
        rev = (root / 'refs/main').read_text('ascii').strip()
        if re.fullmatch('[a-f0-9]{40}', rev):
            return rev
    except (OSError, UnicodeError):
        pass
    return ''


def local(cache, model, remote=None):
    root = folder(cache, model)
    rev = revision(root)
    if not rev:
        return ''
    path = root / 'snapshots' / rev
    try:
        for name in filenames(model):
            size = (path / name).stat().st_size
            if not size or (remote and rev == remote['sha'] and size != remote['files'][name]['size']):
                return ''
    except OSError:
        return ''
    return rev


def connect(url):
    response = urlopen(Request(url, headers={'User-Agent':'Caldera/Whisper', 'Accept-Encoding':'identity'}), timeout=18)
    if response.status != 200 or not response.url.startswith('https://'):
        response.close()
        raise ValueError('Risposta inattesa da Hugging Face.')
    return response


def validate(model, row):
    if not re.fullmatch('[a-f0-9]{40}', row['sha']):
        raise ValueError('Revisione non valida.')
    for name in filenames(model):
        f = row['files'][name]
        limit = 5 * 1024**3 if name == 'model.bin' else 16 * 1024**2
        if not (type(f['size']) is int and 0 < f['size'] <= limit and
                re.fullmatch('([a-f0-9]{40}|[a-f0-9]{64})', f['hash'])):
            raise ValueError('Metadati non validi.')
    if len(row['files']['model.bin']['hash']) != 64:
        raise ValueError('Hash SHA-256 dei pesi assente.')
    return row


def fetch(model):
    try:
        with connect('https://huggingface.co/api/models/' + REPOS[model] + '?blobs=true') as res:
            data = json.loads(res.read(1024**2))
        files = {f['rfilename']: dict(size=f['size'], hash=(f.get('lfs') or {}).get('sha256') or f['blobId'])
                 for f in data['siblings'] if f['rfilename'] in filenames(model)}
        return validate(model, dict(sha=data['sha'], files=files))
    except Exception:
        return None


def read_index():
    try:
        data = json.loads(INDEX.read_text('utf8'))
        rows = {m:validate(m, data['rows'][m]) for m in REPOS if m in data['rows']}
        return int(data['at']), rows
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return 0, {}


def catalog(cache, force):
    with CATALOG_LOCK:
        at, rows = read_index()
        if force or not 0 <= time.time()-at < (86400 if len(rows)==len(REPOS) else 900):
            with ThreadPoolExecutor(max_workers=4) as pool:
                rows = {m:r for m,r in zip(REPOS, pool.map(fetch, REPOS)) if r}
            at = int(time.time())
            tmp = INDEX.with_suffix('.tmp')
            tmp.write_text(json.dumps(dict(at=at,rows=rows)), 'utf8')
            tmp.replace(INDEX)
    items = []
    for m,repo in REPOS.items():
        remote = rows.get(m)
        rev = local(cache, m, remote)
        latest = remote['sha'] if remote else ''
        size = sum(remote['files'][n]['size'] for n in filenames(m)) if remote else 0
        items.append(dict(model=m, repo=repo, current=rev, latest=latest, size=size,
                          update=bool(rev and latest and rev!=latest)))
    return dict(at=at, rows=items, job=status())


def status():
    with JOB_LOCK:
        return JOB.copy()


def check_cancel():
    if CANCEL.is_set():
        raise InterruptedError()


def transfer(stream, info, dest=None):
    size = info['size']
    digest = hashlib.sha256() if len(info['hash']) == 64 else hashlib.sha1(f'blob {size}\0'.encode())
    count = 0
    while True:
        check_cancel()
        chunk = stream.read(1024**2)
        if not chunk:
            break
        count += len(chunk)
        if count > size:
            raise ValueError('Dimensione inattesa. Riprova il download.')
        digest.update(chunk)
        if dest:
            dest.write(chunk)
        with JOB_LOCK:
            JOB['done'] += len(chunk)
    if count != size or digest.hexdigest() != info['hash']:
        raise ValueError('Verifica del file non riuscita. Riprova il download.')


def install(root, model, row, previous):
    rev = row['sha']
    dest = root / 'snapshots' / rev
    result = 'error'
    message = ''
    try:
        root.mkdir(parents=True, exist_ok=True)
        missing = [n for n in filenames(model) if not (dest/n).is_file()]
        if shutil.disk_usage(root).free < sum(row['files'][n]['size'] for n in missing) + 512*1024**2:
            raise ValueError('Spazio insufficiente. Lascia almeno 512 MiB liberi dopo il download.')
        # Regular files in snapshots are supported on Windows without symlink privileges.
        with tempfile.TemporaryDirectory(prefix='.caldera-', dir=root) as tmp:
            stage = Path(tmp)
            for name in filenames(model):
                check_cancel()
                info = row['files'][name]
                if name not in missing:
                    with (dest/name).open('rb') as f:
                        transfer(f, info)
                    continue
                url = f'https://huggingface.co/{REPOS[model]}/resolve/{rev}/{name}?download=true'
                with connect(url) as src, (stage/name).open('xb') as f:
                    transfer(src, info, f)
            with JOB_LOCK:
                check_cancel()
                if revision(root) != previous:
                    raise ValueError('Modello cambiato durante il download. Ripeti il controllo.')
                dest.parent.mkdir(exist_ok=True)
                if dest.exists():
                    for name in missing:
                        # Windows rename refuses any file created concurrently by Whisper.
                        (stage/name).rename(dest/name)
                else:
                    stage.rename(dest)
                ref = root / 'refs/main'
                ref.parent.mkdir(exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=ref.parent, delete=False) as out:
                    out.write(rev.encode('ascii'))
                temp_ref = Path(out.name)
                try:
                    temp_ref.replace(ref)
                finally:
                    temp_ref.unlink(missing_ok=True)
                result = 'complete'
    except InterruptedError:
        result = 'canceled'
    except ValueError as exc:
        message = str(exc)
    except Exception:
        message = 'Download non completato. Controlla rete, spazio e permessi della cartella Whisper.'
    finally:
        with JOB_LOCK:
            JOB.update(active=False, result=result, message=message)


def route(cache, data):
    global WORKER
    action = data['action']
    if action=='modelCatalog':
        return catalog(cache, data.get('force') is True)
    if action=='modelStatus':
        return status()
    if action=='modelCancel':
        with JOB_LOCK:
            if JOB['active'] and JOB['model']==data.get('model'):
                CANCEL.set()
            return status()
    model = data.get('model')
    if action!='modelInstall' or not isinstance(model,str) or model not in REPOS:
        raise ValueError('Modello di dettatura non riconosciuto.')
    at, rows = read_index()
    row = rows.get(model)
    if not row or data.get('revision') != row['sha'] or not 0 <= time.time()-at < 86400:
        raise ValueError('Premi Controlla ora per aggiornare il catalogo.')
    with JOB_LOCK:
        if JOB['active']:
            raise ValueError('Download di dettatura già in corso.')
        if local(cache, model, row)==row['sha']:
            raise ValueError('Modello già aggiornato.')
        root = folder(cache, model)
        CANCEL.clear()
        JOB.clear()
        JOB.update(active=True, model=model, done=0, total=sum(row['files'][n]['size'] for n in filenames(model)))
        WORKER = threading.Thread(target=install, args=(root, model, row, revision(root)), daemon=True)
        WORKER.start()
        return status()
