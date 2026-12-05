"""
Workout file writers.

Each writer is a function ``generate(workout, ftp) -> bytes`` where ``workout``
is anything with ``name``, ``slug``, ``description`` and ``structure`` (the
step list produced by ``engine.progressions.compute_structure``).  In the app
that is a ``WorkoutBlock``; in tests it can be a plain stand-in object.

To add a format: write ``engine/exports/<fmt>.py`` with a ``generate_<fmt>``
function, add one ``ExportFormat`` entry to ``FORMATS`` below, and add tests
to ``tests/unit/test_generators.py``.  The download view and the About page
both read this registry, so nothing else needs to change.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .erg import generate_erg
from .fit import generate_fit
from .zwo import generate_zwo


@dataclass(frozen=True)
class ExportFormat:
    key: str  # URL slug, e.g. "zwo"
    label: str  # shown to people
    extension: str  # including the dot
    content_type: str
    generate: Callable[..., bytes]
    used_by: str  # where the file can be loaded


FORMATS: dict[str, ExportFormat] = {
    f.key: f
    for f in (
        ExportFormat(
            key="zwo",
            label="Zwift workout",
            extension=".zwo",
            content_type="application/xml",
            generate=generate_zwo,
            used_by="Zwift and other apps that read ZWO",
        ),
        ExportFormat(
            key="erg",
            label="ERG file",
            extension=".erg",
            content_type="text/plain",
            generate=generate_erg,
            used_by="TrainerRoad, Golden Cheetah, most smart-trainer software",
        ),
        ExportFormat(
            key="fit",
            label="Garmin FIT workout",
            extension=".fit",
            content_type="application/octet-stream",
            generate=generate_fit,
            used_by="Garmin Connect and Garmin head units",
        ),
    )
}

__all__ = ["FORMATS", "ExportFormat", "generate_erg", "generate_fit", "generate_zwo"]
