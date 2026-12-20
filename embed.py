"""Local, in-process embeddings via fastembed (ONNX on CPU). No Ollama, no network at query time
(models are downloaded once on first use, then cached under .fastembed_cache/)."""
import os
from foothold_config import CFG, ROOT

os.environ.setdefault("FASTEMBED_CACHE_PATH", str(ROOT / ".fastembed_cache"))

_MODEL = None
_DIM = None
# Pinned to CPU on purpose: a query embeds in ~5ms, and bulk indexing must behave the same whether
# or not the optional GPU runtime (gpu-runtime/, used by the reranker) is on the import path.
_CPU = ["CPUExecutionProvider"]
_MAX = CFG["embed"]["max_input_chars"]
_THREADS = max(1, min(int(CFG["embed"].get("threads", 8)), os.cpu_count() or 4))   # never more threads than this machine has cores
# Cap OpenMP so ONNX intra-op threads don't oversubscribe the cores (major slowdown otherwise).
os.environ.setdefault("OMP_NUM_THREADS", str(_THREADS))


def _init():
    global _MODEL, _DIM
    if _MODEL is not None:
        return
    from fastembed import TextEmbedding
    name = CFG["embed"]["model"]
    try:
        _MODEL = TextEmbedding(model_name=name, threads=_THREADS, providers=_CPU)
    except Exception as e:
        fb = CFG["embed"].get("fallback_model", "BAAI/bge-small-en-v1.5")
        print(f"[embed] '{name}' unavailable ({e}); falling back to '{fb}'")
        _MODEL = TextEmbedding(model_name=fb, threads=_THREADS, providers=_CPU)
    _DIM = len(next(iter(_MODEL.embed(["dimension probe"]))))
    print(f"[embed] model ready, dim={_DIM}")


def dim():
    _init()
    return _DIM


def _clip(t):
    t = t or ""
    return t[:_MAX]


def embed_docs(texts, batch_size=128):
    """Embed a list of chunk texts -> list[list[float]] (python floats, lancedb-friendly).
    Single-process, multi-threaded (ONNX intra-op). No fork-per-worker -> bounded memory, no OOM."""
    _init()
    clipped = [_clip(t) for t in texts]
    return [v.tolist() for v in _MODEL.embed(clipped, batch_size=batch_size)]


def embed_query(text):
    """Embed a single query -> list[float]."""
    _init()
    return next(iter(_MODEL.embed([_clip(text)]))).tolist()
