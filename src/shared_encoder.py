"""Shared inference-only encoder; explicit opt-out for comparison."""
import os
from threading import RLock
from functools import lru_cache

_LOCK = RLock()

@lru_cache(maxsize=4)
def _cached(name, device):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(name, device=device)

def get_encoder(name, device=None):
    from sentence_transformers import SentenceTransformer
    if os.getenv("MEDCALL_SHARED_ENCODER", "1") != "1":
        return SentenceTransformer(name, device=device)
    # Resolve the same default device used by SentenceTransformer.
    if device is None:
        from sentence_transformers.util import get_device_name
        device = get_device_name()
    with _LOCK:
        return _cached(name, str(device))

def encode(model, *args, **kwargs):
    # Serialized access: encode may update model device/eval state internally.
    import sys
    monitor = sys.modules.get("react_api.monitoring")
    fn = model.encode
    if monitor is not None and monitor.ENABLED:
        fn = monitor.timed("MiniLM encode", fn)
    with _LOCK:
        return fn(*args, **kwargs)
