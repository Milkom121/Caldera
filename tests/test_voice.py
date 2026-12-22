"""Offline bridge and model update tests. Never access a real microphone or cache."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import caldera_voice as voice
import caldera_whisper_models as hub


class VoiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)
        for obj, attr, value in [(voice, 'CACHE', self.cache), (hub, 'INDEX', self.cache/'index.json')]:
            p = patch.object(obj, attr, value)
            p.start()
            self.addCleanup(p.stop)
        self.root = hub.folder(self.cache, 'tiny')
        self.old = 'a'*40
        self.rev = 'b'*40
        self.contents = {f:f.encode() for f in hub.filenames('tiny')}
        self.original = self.root/'snapshots'/self.old
        self.original.mkdir(parents=True)
        for f, data in self.contents.items():
            (self.original/f).write_bytes(data)
        (self.root/'refs').mkdir()
        (self.root/'refs/main').write_text(self.old)
        files = {f:dict(hash=hashlib.sha256(data).hexdigest(), size=len(data)) for f,data in self.contents.items()}
        hub.INDEX.write_text(json.dumps(dict(at=time.time(),rows={'tiny':dict(sha=self.rev, files=files)})))

    def run_job(self, source, cancel=False):
        with patch.object(hub, 'connect', source):
            voice.route(dict(action='modelInstall', model='tiny', revision=self.rev))
            if cancel:
                voice.route(dict(action='modelCancel', model='tiny'))
            hub.WORKER.join(timeout=3)
            self.assertFalse(hub.status()['active'])
        self.assertTrue((self.original/'model.bin').is_file())
        return hub.status()['result']

    def test_update(self):
        row = voice.route(dict(action='modelCatalog'))['rows'][0]
        self.assertTrue(row['update'])
        def source(url):
            self.assertIn('/resolve/'+self.rev+'/', url)
            return io.BytesIO(self.contents[url.split('?')[0].split('/')[-1]])
        self.assertEqual(self.run_job(source), 'complete')
        self.assertEqual(hub.local(self.cache,'tiny'), self.rev)
        self.assertFalse(voice.route(dict(action='modelCatalog'))['rows'][0]['update'])

    def test_corruption(self):
        self.assertEqual(self.run_job(lambda _:io.BytesIO(b'x'*len('config.json'))), 'error')
        self.assertEqual(hub.local(self.cache,'tiny'), self.old)

    def test_cancel(self):
        def slow(_):
            hub.CANCEL.wait(1)
            return io.BytesIO(b'')
        self.assertEqual(self.run_job(slow,True), 'canceled')
        self.assertEqual(hub.local(self.cache,'tiny'), self.old)

    def test_validation(self):
        for m,r in [('other', self.rev), ('tiny',self.old)]:
            with self.assertRaises(ValueError):
                voice.route(dict(action='modelInstall',model=m,revision=r))
        (self.original/'vocabulary.txt').unlink()
        self.assertEqual(voice.installed(), [])

    def test_auto(self):
        with patch.object(voice.subprocess,'check_output',return_value='1200'):
            self.assertEqual(voice.choose_device('small','auto',{}),'cpu')
            self.assertEqual(voice.choose_device('small','auto',dict(model='small',backend='cuda')),'auto')
        with patch.object(voice.subprocess,'check_output',return_value='7000'):
            self.assertEqual(voice.choose_device('small','auto',{}),'auto')
            self.assertEqual(voice.choose_device('small','cpu',{}),'cpu')

    def test_switch_and_check_runtime(self):
        before = dict(recording=False,model='large-v3-turbo',backend='cuda',extra=[voice.COHERE])
        after = dict(recording=False,model=voice.COHERE,backend='cpu')
        command = dict(action='activate',model=voice.COHERE,device='auto')
        with patch.object(voice,'installed',return_value=[voice.COHERE]), \
             patch.object(voice.psutil,'virtual_memory') as memory, \
             patch.object(voice,'health',side_effect=[before,after,before,before]), \
             patch.object(voice,'request',side_effect=[{},dict(status='success')]*2) as req:
            memory.return_value.available=8*2**30
            result = voice.route(command)
            self.assertEqual((result['model'],result['device']),(voice.COHERE,'cpu'))
            self.assertEqual(req.call_args.args,('/load_model',dict(model_size=voice.COHERE,device='auto')))
            with self.assertRaises(ValueError):
                voice.route(command)

    def test_switch_never_interrupts_recording(self):
        with patch.object(voice,'health',return_value=dict(recording=True)), \
             patch.object(voice,'request') as req:
            with self.assertRaises(ValueError):
                voice.route(dict(action='activate',model='tiny'))
            req.assert_not_called()

    def test_cohere_requires_native_support(self):
        data = dict(model=voice.COHERE, language='it', mode='quality', device='cuda',
                    context='Whisper only', punctuation=True)
        with patch.object(voice, 'installed', return_value=[voice.COHERE]):
            with self.assertRaises(ValueError):
                voice.params(data, {})
            status = dict(model=voice.COHERE, backend='cpu', extra=[voice.COHERE])
            args = voice.params(data, status)
            self.assertEqual(args['model_size'], voice.COHERE)
            self.assertEqual(args['device'], 'auto')
            self.assertFalse(args['enhanced_punctuation'])
            self.assertIsNone(args['context_prompt'])
            with self.assertRaises(ValueError):
                voice.params(dict(data, language='ru'), status)

    def test_options(self):
        data = dict(model='tiny',language='it',mode='quality',mic=0,device='cpu',context='Caldera',punctuation=True)
        with patch.object(voice,'request',return_value=dict(inputs=[dict(id=0)])):
            args = voice.params(data,dict(model='tiny',backend='cpu'))
            self.assertEqual(args,dict(model_size='tiny',language='it',transcription_mode='quality',
                device_index=0,device='cpu',context_prompt='Caldera',enhanced_punctuation=False))
            with self.assertRaises(ValueError):
                voice.params(dict(data,mic=3),{})


if __name__ == '__main__':
    unittest.main()
