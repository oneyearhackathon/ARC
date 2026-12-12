"""Version-controlled onboard software (Python-subset sources)."""
from pathlib import Path

_DIR = Path(__file__).parent


def source(name, **overrides):
    """Load a controller source, optionally overriding its top-level tunables."""
    text = (_DIR / f"{name}.py").read_text()
    for k, v in overrides.items():
        lines = text.split("\n")
        for i, ln in enumerate(lines):
            if ln.startswith(f"{k} = "):
                lines[i] = f"{k} = {v!r}"
                break
        else:
            raise KeyError(k)
        text = "\n".join(lines)
    return text
