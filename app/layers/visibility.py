"""Resolve overlay visibility and the interval until the next timeline change."""
import os

try:
    from capcap_rust_accel import active_layers
except (ImportError, OSError):
    active_layers = None

if os.getenv("CAPCAP_RUST_LAYERS") == "0":
    active_layers = None


def layer_window(layers, seconds, is_active):
    if active_layers is not None:
        try:
            rows = [(layer.start or 0., layer.end or 0., bool(layer.visible)) for layer in layers]
            return active_layers(rows, seconds)
        except (TypeError, ValueError, AttributeError, OverflowError):
            # Legacy layers may use start_time/end_time or numeric strings.
            pass
    left, right = 0., float("inf")
    indices = []
    for i, layer in enumerate(layers):
        if is_active(layer, seconds):
            indices.append(i)
        try:
            start = getattr(layer, "start", None)
            end = getattr(layer, "end", None)
            if start is None:
                start = getattr(layer, "start_time", 0.)
            if end is None:
                end = getattr(layer, "end_time", 0.)
            start, end = max(0., float(start or 0.)), float(end or 0.)
        except (TypeError, ValueError):
            continue
        if end > start:
            for boundary in (start, end):
                if boundary <= seconds:
                    left = max(left, boundary)
                else:
                    right = min(right, boundary)
    return indices, left, right
