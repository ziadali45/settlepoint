"""Text rendering for CLI payloads.

Renderers format only: every value shown here was derived in the domain
layer. The shape is deliberately plain (``key: value`` lines, indented
nesting) so output stays greppable and stable for shell pipelines.
"""

from __future__ import annotations

from typing import Any


def render_text(payload: Any, indent: int = 0) -> str:
    pad = "  " * indent
    if isinstance(payload, dict):
        if not payload:
            return f"{pad}(empty)"
        lines = []
        for key, value in payload.items():
            if isinstance(value, (dict, list)) and value:
                lines.append(f"{pad}{key}:")
                lines.append(render_text(value, indent + 1))
            elif isinstance(value, list):
                lines.append(f"{pad}{key}: (none)")
            else:
                lines.append(f"{pad}{key}: {value}")
        return "\n".join(lines)
    if isinstance(payload, list):
        if not payload:
            return f"{pad}(none)"
        return "\n".join(render_text(item, indent) for item in payload)
    return f"{pad}{payload}"
