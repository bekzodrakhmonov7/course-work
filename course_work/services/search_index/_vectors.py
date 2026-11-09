"""Vector maths shared by indexing and search: padding to the stored width, cosine distance."""

import json
import math

from course_work.models import MAX_EMBEDDING_DIM


def pad_vector(vec: list[float]) -> list[float]:
    """Pad a vector to MAX_EMBEDDING_DIM with zeros.

    Handles numpy arrays (via .tolist()) and string representations
    (via json.loads) so any embedding provider works.
    """
    if vec is None:
        return [0.0] * MAX_EMBEDDING_DIM

    if hasattr(vec, "tolist"):
        vec = vec.tolist()

    if isinstance(vec, str):
        try:
            vec = json.loads(vec)
        except json.JSONDecodeError:
            vec = [float(v.strip()) for v in vec.strip("[]").split(",") if v.strip()]

    if not isinstance(vec, list):
        raise TypeError(f"Expected list-like vector, got {type(vec).__name__}")

    if len(vec) >= MAX_EMBEDDING_DIM:
        return vec[:MAX_EMBEDDING_DIM]
    return vec + [0.0] * (MAX_EMBEDDING_DIM - len(vec))


def cosine_distance(a: list[float], b: list[float]) -> float:
    """Cosine distance (1 - cosine similarity), matching pgvector's `<=>`.

    A zero vector has no direction, so its distance to anything is 1.
    """
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 1.0
    return 1.0 - dot / (norm_a * norm_b)
