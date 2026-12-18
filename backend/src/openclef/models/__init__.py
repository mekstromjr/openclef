"""ORM model registry.

Importing this module ensures every model is attached to `Base.metadata`
so Alembic autogenerate sees the full schema. Add new model modules here
when they land.
"""
from __future__ import annotations

from openclef.models.annotation import Annotation, AnnotationRevision  # noqa: F401
from openclef.models.enrichment import EnrichmentJob  # noqa: F401
from openclef.models.flow import PartFlow  # noqa: F401
from openclef.models.library import Arrangement, ArrangementTag, Part, Tag  # noqa: F401
from openclef.models.notification import Notification  # noqa: F401
from openclef.models.operations import BackupRun, StoragePurge  # noqa: F401
from openclef.models.setlist import Setlist, SetlistItem  # noqa: F401
from openclef.models.track import Track  # noqa: F401
from openclef.models.sharing import (  # noqa: F401
    Group,
    GroupMember,
    SetlistShare,
    ShareRequest,
)
from openclef.models.user import User, UserSettings  # noqa: F401

__all__ = [
    "Annotation",
    "BackupRun",
    "ArrangementShare",
    "Group",
    "GroupMember",
    "Partnership",
    "SetlistShare",
    "AnnotationRevision",
    "Arrangement",
    "ArrangementTag",
    "EnrichmentJob",
    "Part",
    "Setlist",
    "SetlistItem",
    "StoragePurge",
    "Tag",
    "User",
    "UserSettings",
]
