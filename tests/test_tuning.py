"""Offline resource policy and engine lifecycle tests. No GPU or model files needed."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import caldera_tuning as tuning

LEGACY = "--model test.basalt --max-context 16384 --expert-cache 280 --spec 0 --ram-reserve-mib 8192 --vram-reserve-mib 1024".split()
MISTRAL = tuning.Pack("mistral5", 47328, True)
QWEN = tuning.Pack("qwen4exp", 17280, True)


def machine(vram=12500, ram=30000):
    return dict(vram=16303 << 20, freeGpu=vram << 20, ram=64000 << 20, freeRam=ram << 20)


class Policy(unittest.TestCase):
    def test_sizes_and_drafters(self):
        for mem, spec in [(30000, 0), (60000, 4)]:
            plan = tuning.plan(LEGACY, MISTRAL, machine(ram=mem))
            self.assertEqual(plan["spec"], spec)
            self.assertEqual(plan["expert-cache"], "auto")
            self.assertNotIn("max-context", plan)
        self.assertEqual(tuning.plan([], QWEN, machine())["spec"], 8)
        self.assertEqual(tuning.plan([], QWEN, machine(6500))["spec"], 0)
        self.assertNotIn("spec", tuning.plan([], tuning.Pack("qwen4exp", 10330, False), machine()))
        self.assertEqual(tuning.plan([], tuning.Pack("dense", 0, False), machine()), {})
        self.assertEqual(tuning.plan([], QWEN, machine(0)), {})

    def test_respect_user_settings(self):
        busy = dict(machine(), cores=16, cpuLoad=34)
        self.assertEqual(tuning.plan(LEGACY, MISTRAL, busy)["pool-workers"], 8)
        self.assertNotIn("pool-workers", tuning.plan(LEGACY+["--pool-workers", "5"], MISTRAL, busy))
        self.assertFalse(tuning.eligible([], {"CUDA_VISIBLE_DEVICES": "0,1"}))
        self.assertFalse(tuning.eligible(["--gpu", "1"], {}))
        self.assertFalse(tuning.eligible(["--resident-budget-gib", "12"], {}))
        self.assertFalse(tuning.plan(["--expert-cache", "900"], MISTRAL, machine()))
        plan = tuning.plan(["--spec", "0", "--ram-reserve-mib", "8192"], QWEN, machine())
        self.assertNotIn("spec", plan)
        self.assertNotIn("ram-reserve-mib", plan)

    def test_prompt_headroom(self):
        log = "prompt reserve: 6087 MiB free above the VRAM reserve\n6115 MiB of VRAM free with everything loaded"
        self.assertTrue(tuning.short_of_kv(log, 1280))
        self.assertFalse(tuning.short_of_kv(log.replace("6115", "8200"), 1280))
        self.assertFalse(tuning.short_of_kv("", 1280))


class Dummy:
    def __init__(self):
        self.model_path = "test.basalt"
        self.spawn = ("exe", list(LEGACY), None, None, {"CUDA_VISIBLE_DEVICES": "0"})
        self.calls = []
        self.info = {}
        self.log_path = None
        self.proc = self
        self.fail = self.running = False

    def poll(self):
        return None if self.running else 1

    def _start(self, *, lazy=False):
        if not lazy:
            self.calls.append(self.spawn[1])
            if self.fail:
                self.fail = False
                raise RuntimeError("rejected")


class Lifecycle(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for obj in [patch.object(tuning, "PREFS", Path(folder.name)/"p.json"),
                    patch.object(tuning, "inspect_pack", return_value=MISTRAL),
                    patch.object(tuning, "_last", {})]:
            obj.start()
            self.addCleanup(obj.stop)
        self.memory = machine()
        self.engine = tuning.tuned_engine(Dummy, RuntimeError, lambda: self.memory)()

    def test_every_restart_and_opt_out(self):
        engine = self.engine
        engine._start(lazy=True)
        self.assertFalse(engine.calls)
        engine._start()
        self.assertEqual(tuning.option(engine.calls[-1], "spec"), "0")
        self.memory = machine(ram=60000)
        engine._start()
        self.assertEqual(tuning.option(engine.calls[-1], "spec"), "4")
        self.assertEqual(engine.spawn[1], LEGACY)
        tuning.set_auto(engine.model_path, False)
        self.assertTrue(tuning.status("different.basalt")["auto"])
        engine._start()
        self.assertEqual(engine.calls[-1], LEGACY)
        self.assertEqual(tuning.status(engine.model_path)["last"]["mode"], "original")

    def test_fallback_once(self):
        engine = self.engine
        engine.fail = True
        engine._start()
        self.assertEqual(len(engine.calls), 2)
        self.assertEqual(engine.calls[-1], LEGACY)
        self.assertEqual(tuning.status(engine.model_path)["last"]["mode"], "fallback")

    def test_do_not_retry_while_child_alive(self):
        engine = self.engine
        engine.running = engine.fail = True
        with self.assertRaises(RuntimeError):
            engine._start()
        self.assertEqual(len(engine.calls), 1)
        self.assertEqual(engine.spawn[1], LEGACY)
