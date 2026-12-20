"""Local cross-encoder reranker via fastembed (ONNX; the fast model on the GPU when gpu-runtime/ is present, else CPU). RRF is only a rank-fusion, so the
top-k was unstable across phrasings; this reorders the fused candidate pool by true query<->doc
relevance. TWO MODES: a lean default ('fast', a small MiniLM cross-encoder) and an opt-in 'deep'
mode (the larger, most-accurate model) the user flips via the UI switch. Each mode is its own lazy
singleton with the same memory-safe posture as embed.py (single-process ONNX, no torch, no fork).
Used ONLY in retrieve._fuse (hybrid + tool_hits); the /k keyword path stays BM25-only. Models are
downloaded once to .fastembed_cache then run offline. Degrades gracefully to RRF order on failure."""
import os
from foothold_config import CFG, ROOT

os.environ.setdefault("FASTEMBED_CACHE_PATH", str(ROOT / ".fastembed_cache"))

_RCFG = (CFG.get("retrieval", {}) or {}).get("rerank", {}) or {}
_THREADS = max(1, min(int(_RCFG.get("threads", 16)), os.cpu_count() or 4))   # never more threads than this machine has cores
# Reranking runs once per query (not during bulk indexing), so more cores than the embedder's 8.
os.environ.setdefault("OMP_NUM_THREADS", str(_THREADS))


def _build_profiles():
    """mode -> profile dict. Supports the new `modes:` map and the legacy flat keys (back-compat)."""
    modes = _RCFG.get("modes")
    if modes:
        prof = {m: dict(cfg or {}) for m, cfg in modes.items()}
        default = _RCFG.get("default_mode") or next(iter(prof), "deep")
    else:  # legacy flat config -> a single 'deep' profile so nothing breaks
        prof = {"deep": {
            "model": _RCFG.get("model", "BAAI/bge-reranker-v2-m3-int8"),
            "batch_size": int(_RCFG.get("batch_size", 16)),
            "pool": int(_RCFG.get("pool", 64)),
            "max_doc_chars": int(_RCFG.get("max_doc_chars", 2048)),
        }}
        default = "deep"
    return prof, default


_PROFILES, DEFAULT_MODE = _build_profiles()
_MODELS = {}      # mode -> TextCrossEncoder (lazy)
_ON_GPU = {}      # mode -> True when that model runs on the graphics card
_DISABLED = {}    # mode -> True once load/score fails for that mode


def enabled():
    return bool(_RCFG.get("enabled", False))


def default_mode():
    return DEFAULT_MODE


def profile(mode=None):
    """Full profile dict for a mode (falls back to the default mode / first profile)."""
    mode = mode or DEFAULT_MODE
    return _PROFILES.get(mode) or _PROFILES.get(DEFAULT_MODE) or next(iter(_PROFILES.values()), {})


def _device(mode):
    """'cuda' or 'cpu' for a mode: the mode's own `device`, else the global one (default auto)."""
    d = str(profile(mode).get("device", _RCFG.get("device", "auto"))).lower()
    return "cpu" if d == "cpu" else "cuda"


def _build(name, cuda):
    """Create the cross-encoder. cuda=True -> the graphics card via onnxruntime's CUDA provider
    (raises if that provider is not really in use, so the caller can fall back); else CPU."""
    from fastembed.rerank.cross_encoder import TextCrossEncoder
    if not cuda:
        return TextCrossEncoder(model_name=name, threads=_THREADS, lazy_load=True, providers=["CPUExecutionProvider"])
    import onnxruntime as ort
    if "CUDAExecutionProvider" not in ort.get_available_providers():
        raise RuntimeError("this onnxruntime build has no CUDA provider")
    try:
        ort.preload_dlls()          # load the CUDA/cuDNN libraries shipped beside the GPU runtime
    except Exception:
        pass
    # Cap the card's memory use so the reranker never crowds out other GPU work (e.g. hashcat).
    opts = {"gpu_mem_limit": int(float(_RCFG.get("gpu_mem_gb", 2)) * (1 << 30)),
            "arena_extend_strategy": "kSameAsRequested"}
    m = TextCrossEncoder(model_name=name, threads=_THREADS,
                         providers=[("CUDAExecutionProvider", opts), "CPUExecutionProvider"])
    if "CUDAExecutionProvider" not in m.model.model.get_providers():
        raise RuntimeError("CUDA provider did not load (driver or library problem)")
    return m


def _init(mode):
    if mode in _MODELS or _DISABLED.get(mode):
        return
    name = profile(mode).get("model", "BAAI/bge-reranker-v2-m3-int8")
    if _device(mode) == "cuda":
        try:
            _MODELS[mode] = _build(name, True)
            _ON_GPU[mode] = True
            print(f"[rerank] model ready [{mode}]: {name} on GPU")
            return
        except Exception as e:
            print(f"[rerank] GPU not used for [{mode}] ({type(e).__name__}: {str(e)[:160]}); using CPU")
    try:
        _MODELS[mode] = _build(name, False)
        _ON_GPU[mode] = False
        print(f"[rerank] model ready [{mode}]: {name} (threads={_THREADS})")
    except Exception as e:
        _DISABLED[mode] = True
        print(f"[rerank] '{name}' [{mode}] unavailable ({e}); falling back to RRF order")


def warm(mode=None):
    """Load the model and run one tiny pass so the first real query does not pay the start-up cost."""
    try:
        rerank("warm up", ["warm up the reranker"], mode)
    except Exception:
        pass


def rerank(query, docs, mode=None):
    """Score each doc text against the query -> list[float] aligned to `docs` (higher = more
    relevant), using the given mode's model/cap/batch. Returns None when disabled/unavailable/failed,
    so callers keep the RRF order."""
    if not enabled() or not docs:
        return None
    mode = mode or DEFAULT_MODE
    _init(mode)
    model = _MODELS.get(mode)
    if model is None:
        return None
    prof = profile(mode)
    maxdoc = int(prof.get("max_doc_chars", 2048))
    batch = int(prof.get("batch_size", 16))
    if not _ON_GPU.get(mode) and prof.get("cpu_batch_size"):
        # On CPU a big batch pads every doc to the longest one: batch 2 scored the same pool in
        # 1.0s instead of 2.1s with bit-identical scores (measured 2026-11-22). GPU keeps batch_size.
        batch = int(prof["cpu_batch_size"])
    # Cap each doc's length (relevance scoring only — full text still reaches the answer) and
    # score in small batches: attention memory is batch*seq^2, so this bounds the peak.
    clipped = [((d or "")[:maxdoc]) for d in docs]
    try:
        return [float(s) for s in model.rerank(query, clipped, batch_size=batch)]
    except Exception as e:
        if _ON_GPU.get(mode):
            # The card failed mid-run (out of memory while something else is using it, driver
            # hiccup). Do not drop to unranked results: rebuild on CPU and score again.
            print(f"[rerank] GPU scoring failed [{mode}] ({type(e).__name__}: {str(e)[:160]}); retrying on CPU")
            try:
                _MODELS[mode] = model = _build(prof.get("model", "BAAI/bge-reranker-v2-m3-int8"), False)
                _ON_GPU[mode] = False
                return [float(s) for s in model.rerank(query, clipped, batch_size=batch)]
            except Exception as e2:
                e = e2
        print(f"[rerank] scoring failed [{mode}] ({e}); falling back to RRF order")
        return None
