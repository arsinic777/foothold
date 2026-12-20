"""Config loader. Resolves paths relative to the project root and loads .env."""
import os
import pathlib
import yaml

ROOT = pathlib.Path(__file__).resolve().parent


def _load_env():
    """Minimal .env loader (no external dep). Does not overwrite existing env vars."""
    envf = ROOT / ".env"
    if envf.exists():
        for line in envf.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


_load_env()

with open(ROOT / "config.yaml") as f:
    CFG = yaml.safe_load(f)


def path(key):
    """Resolve a configured path (under paths:) to an absolute Path, relative to ROOT."""
    p = pathlib.Path(CFG["paths"][key])
    return p if p.is_absolute() else (ROOT / p)


def abspath(p):
    p = pathlib.Path(p)
    return p if p.is_absolute() else (ROOT / p)


def _gpu_runtime():
    """Optional GPU build of onnxruntime (+ the CUDA/cuDNN libraries) kept OUTSIDE the venv, in
    gpu-runtime/. Putting it first on the import path lets the reranker run on the graphics card
    (~0.4s instead of 2-5s per pass, identical scores). Must happen before onnxruntime is imported,
    which is why it lives here: every module imports foothold_config first. To go back to the venv's CPU
    build set retrieval.rerank.device: cpu, or delete the folder."""
    import sys
    dev = str((((CFG.get("retrieval") or {}).get("rerank") or {}).get("device", "auto"))).lower()
    d = ROOT / "gpu-runtime"
    if dev != "cpu" and (d / "onnxruntime").is_dir() and "onnxruntime" not in sys.modules:
        sys.path.insert(0, str(d))


_gpu_runtime()

# Ensure runtime dirs exist
for _k in ("index_dir", "repos_dir", "webdocs_dir", "web_cache_dir", "logs_dir"):
    path(_k).mkdir(parents=True, exist_ok=True)

TABLE_NAME = "foothold"
