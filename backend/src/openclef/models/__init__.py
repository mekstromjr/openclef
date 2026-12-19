"""ORM model registry.

Importing this module ensures every model is attached to `Base.metadata`
so Alembic autogenerate sees the full schema. Add new model modules here
when they land.
"""

from __future__ import annotations

from openclef.models.annotation import Annotation, AnnotationRevision
from openclef.models.enrichment import EnrichmentJob
from openclef.models.flow import PartFlow  # noqa: F401
from openclef.models.library import Arrangement, ArrangementTag, Part, Tag
from openclef.models.notification import Notification  # noqa: F401
from openclef.models.operations import BackupRun, StoragePurge
from openclef.models.setlist import Setlist, SetlistItem
from openclef.models.sharing import (  # noqa: F401
    Group,
    GroupMember,
    SetlistShare,
    ShareRequest,
)
from openclef.models.track import Track  # noqa: F401
from openclef.models.user import User, UserSettings

__all__ = [
    "Annotation",
    "AnnotationRevision",
    "Arrangement",
    "ArrangementShare",
    "ArrangementTag",
    "BackupRun",
    "EnrichmentJob",
    "Group",
    "GroupMember",
    "Part",
    "Partnership",
    "Setlist",
    "SetlistItem",
    "SetlistShare",
    "StoragePurge",
    "Tag",
    "User",
    "UserSettings",
]
