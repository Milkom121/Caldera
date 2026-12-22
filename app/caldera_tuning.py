"""Per-load resource policy for Caldera's single GPU Basalt runtime."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path

MIB = 1 << 20
PREFS = Path(__file__).with_name("studio-tuning.json")
_lock = threading.RLock()
_last = {}


def key(path):
    return hashlib.sha256(os.path.normcase(os.path.abspath(path)).encode()).hexdigest()


def _disabled():
    try:
        values = json.loads(PREFS.read_text("utf-8"))
        return set(values) if isinstance(values, list) else set()
    except (ValueError, OSError, TypeError):
        return set()


def set_auto(path, enabled):
    with _lock:
        disabled = _disabled()
        (disabled.discard if enabled else disabled.add)(key(path))
        tmp = PREFS.with_suffix(".tmp")
        tmp.write_text(json.dumps(sorted(disabled)), encoding="utf-8")
        os.replace(tmp, PREFS)


def status(path):
    with _lock:
        k = key(path)
        return dict(auto=k not in _disabled(), last=_last.get(k))


@dataclass(frozen=True)
class Pack:
    arch: str
    experts: int  # MiB, from the experts section alone
    mtp: bool


def inspect_pack(path):
    from serve.engine.modelfile import ModelFile
    file = ModelFile(str(path))
    meta = json.loads(file.read("meta"))
    kv = meta.get("gguf_kv") or {}
    arch = kv.get("general.architecture", "")
    return Pack(arch, file.sections.get("experts", (0, 0))[1] // MIB,
                bool(kv.get(arch + ".nextn_predict_layers") or "mtp/experts" in file.sections))


def resources():
    import psutil
    import basalt_studio
    load = psutil.cpu_percent(interval=0.25)
    return dict(basalt_studio.hardware(), cores=psutil.cpu_count(logical=False) or 0, cpuLoad=load)


def option(args, name):
    for i in range(len(args) - 2, -1, -1):
        if args[i] == "--" + name:
            return args[i + 1]


def replace(args, changes):
    result = list(args)
    for name, value in changes.items():
        flag = "--" + name
        if flag in result:
            result[len(result) - result[::-1].index(flag)] = str(value)
        else:
            result.extend([flag, str(value)])
    return result


def eligible(args, env):
    visible = (env or os.environ).get("CUDA_VISIBLE_DEVICES", "0")
    return (visible == "0" and option(args, "gpu") in (None, "0")
            and not set(args).intersection({"--gpu-mode", "--mmap-experts", "--resident-budget-gib",
                                            "--shared-expert-arena", "--no-pool", "--expert-profile"}))


def plan(args, pack, hw):
    """Leave explicit expert placement and user overrides intact. Units here are MiB."""
    gpu, free, ram, available = (hw[n] // MIB for n in ("vram", "freeGpu", "ram", "freeRam"))
    if min(gpu, free, ram, available) <= 0 or not pack.experts:
        return {}
    mistral = pack.arch == "mistral5"
    old = mistral and all(option(args, k) == v for k, v in (
        ("expert-cache", "280"), ("spec", "0"), ("ram-reserve-mib", "8192"), ("vram-reserve-mib", "1024")))
    if not old and option(args, "expert-cache") not in (None, "auto"):
        return {}
    changes = {}
    # Keep room for embeddings, the mapped file cache and active desktop apps.
    # On a single Windows card, Basalt may use file-backed reads with Mistral MTP.
    spill = available < pack.experts + 8192
    qwen = pack.arch == "qwen4exp"
    standard_qwen = (qwen and option(args, "ram-reserve-mib") == "4096"
                     and option(args, "vram-reserve-mib") == "1024")
    if old or standard_qwen or not option(args, "ram-reserve-mib"):
        guard = 5120 if qwen and spill and pack.experts > 32768 else 4096
        if available < 20480 and spill:
            guard = max(guard, 6144)
        changes["ram-reserve-mib"] = min(guard, max(2048, ram // 8), max(2048, available // 3))
    if old or standard_qwen or not option(args, "vram-reserve-mib"):
        large = gpu >= 23552 or (qwen and pack.experts > 32768)
        changes["vram-reserve-mib"] = 1536 if free >= 10240 and large else 1024 if free >= 7680 else 768
    if mistral or qwen:
        # Native sizing sees the actual workspace, KV, quantization and driver overhead.
        changes["expert-cache"] = "auto"
    if mistral:
        if old or option(args, "spec") is None:
            changes["spec"] = 4 if pack.mtp and free >= 10240 and not spill else 0
        # With other compute jobs sharing the desktop, leave physical cores available.
        if (spill and hw.get("cores", 0) >= 12 and hw.get("cpuLoad", 0) >= 25
                and not option(args, "pool-workers") and not option(args, "pool-affinity")):
            changes["pool-workers"] = hw["cores"] // 2
    elif qwen and pack.mtp and option(args, "spec") is None:
        changes["spec"] = 8 if free >= 10240 and available >= 16384 else 0
    return changes


def short_of_kv(log, reserve):
    """Basalt 0.10 can report READY while non-evictable homes block the first KV allocation."""
    staging = re.search(r"prompt reserve: (\d+) MiB free above the VRAM reserve", log)
    loaded = re.search(r"(\d+) MiB of VRAM free with everything loaded", log)
    return bool(staging and loaded and int(loaded[1]) < int(staging[1]) + reserve + 256)


def check_launch(engine, args):
    if not engine.log_path:
        return False
    try:
        with open(engine.log_path, "rb") as log:
            log.seek(engine.log_start)
            text = log.read(2 << 20).decode("utf-8", "replace")
    except OSError:
        return False
    return short_of_kv(text, int(option(args, "vram-reserve-mib") or 0))


def remember(engine, path, mode, args):
    info = engine.info
    details = dict(mode=mode, spec=info.get("spec"), slots=info.get("expert_slots"),
                   ram=info.get("ram_experts_mib"), disk=info.get("spill_bytes", 0),
                   reserve=option(args, "vram-reserve-mib"), guard=option(args, "ram-reserve-mib"),
                   workers=option(args, "pool-workers"))
    with _lock:
        _last[key(path)] = details
    print(f"[Caldera] {Path(path).name} {details}", flush=True)


def tuned_engine(base, startup_error, hardware):
    """Wrap the Caldera server's class only. Every cold load starts from the saved model settings."""
    class TunedEngine(base):
        def _start(self, *, lazy=False):
            if lazy:
                return super()._start(lazy=True)
            saved = self.spawn
            exe, original, cwd, log, env = saved
            path = Path(cwd or ".") / self.model_path
            mode, args = "original", original
            try:
                if status(path)["auto"] and eligible(original, env):
                    pack = inspect_pack(path)
                    changes = plan(original, pack, hardware())
                    args = replace(original, changes)
                    mode = "auto" if changes else "native"
            except Exception as exc:
                print(f"[Caldera] Profili originali per {path.name}: {exc}", flush=True)
                mode, args = "fallback", original
            if args != original:
                self.spawn = (exe, args, cwd, log, env)
                try:
                    super()._start()
                except startup_error as exc:
                    if self.proc is None or self.proc.poll() is None:
                        raise
                    print(f"[Caldera] Caricamento automatico rifiutato: {exc}", flush=True)
                else:
                    if pack.arch != "mistral5" or not check_launch(self, args):
                        remember(self, path, mode, args)
                        return
                    print("[Caldera] Memoria insufficiente per la cache del contesto.", flush=True)
                    self.close()
                finally:
                    self.spawn = saved
                mode = "fallback"
            super()._start()
            remember(self, path, mode, original)
    return TunedEngine
