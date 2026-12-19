"""Who can see what (openclef#85, TRD section 3.5).

**The library is shared.** Every signed-in member sees, plays and edits
every piece (its parts, files, details and tags); nobody owns a piece.
`arrangements.added_by` records who added it, for reference only. Deleting
a piece is for admins (`can_delete_piece`), since it's gone for everyone.

**Setlists are personal.** A user can see a setlist if:
  1. they made it (own it);
  2. it is shared with them directly, or with a group they belong to.

They may add to and reorder it with a contribute ("Can edit") share;
only its owner renames, deletes or shares it. Being an admin grants
nothing here: admins manage accounts, not other people's setlists.

These functions return SQL conditions that every read path filters on, so
no endpoint decides visibility on its own. `visible_arrangements` stays
as the one place a piece's visibility is decided, even though it now lets
every member through.
"""

from __future__ import annotations

from sqlalchemy import ColumnElement, Select, and_, or_, select

from openclef.models.enums import SharePermission, UserRole
from openclef.models.library import Arrangement, Part
from openclef.models.setlist import Setlist
from openclef.models.sharing import GroupMember, SetlistShare
from openclef.models.track import Track
from openclef.models.user import User


def _groups_of(user: User) -> Select:
    return select(GroupMember.group_id).where(GroupMember.user_id == user.id)


def setlist_paths(user: User) -> dict[str, ColumnElement[bool]]:
    """Each way `user` can reach a setlist, by name. The one source for both
    `visible_setlists` and "how you have access"."""
    return {
        "owner": Setlist.owner_id == user.id,
        "direct": Setlist.id.in_(
            select(SetlistShare.setlist_id).where(SetlistShare.user_id == user.id)
        ),
        "group": Setlist.id.in_(
            select(SetlistShare.setlist_id).where(SetlistShare.group_id.in_(_groups_of(user)))
        ),
    }


def visible_setlists(user: User) -> ColumnElement[bool]:
    """WHERE clause on `Setlist` for the setlists `user` can see. A deleted
    one is hidden from everyone, its owner included, who reaches it only
    through Recently deleted (services.recovery)."""
    return and_(Setlist.deleted_at.is_(None), or_(*setlist_paths(user).values()))


def visible_arrangements(user: User) -> ColumnElement[bool]:
    """WHERE clause on `Arrangement` for the pieces `user` can see: all of
    them, for any signed-in member (the library is shared), except deleted
    ones. A deleted piece waits for its purge hidden from everyone, admins
    included; they reach it only through the recently deleted list
    (openclef#45)."""
    return Arrangement.deleted_at.is_(None)


def visible_parts(user: User) -> ColumnElement[bool]:
    """WHERE clause on `Part` for the parts `user` can open: not deleted,
    on a piece they can see. Every read of a part goes through this, the
    way pieces go through `visible_arrangements`; a deleted part is reached
    only through Recently deleted."""
    piece = select(Arrangement.id).where(visible_arrangements(user))
    return and_(Part.deleted_at.is_(None), Part.arrangement_id.in_(piece))


def live_tracks() -> ColumnElement[bool]:
    """WHERE clause on `Track` for tracks in the library: not deleted, on a
    piece that isn't deleted, and on a part that isn't, if pinned to one.
    A track never gets a delete mark of its own when its part or piece is
    deleted, so restoring them brings it back (openclef#95)."""
    piece = select(Arrangement.id).where(Arrangement.deleted_at.is_(None))
    part = select(Part.id).where(Part.deleted_at.is_(None))
    return and_(
        Track.deleted_at.is_(None),
        Track.arrangement_id.in_(piece),
        or_(Track.part_id.is_(None), Track.part_id.in_(part)),
    )


def visible_tracks(user: User) -> ColumnElement[bool]:
    """WHERE clause on `Track` for the tracks `user` can play: live ones
    on pieces they can see. Every read of a track goes through this."""
    piece = select(Arrangement.id).where(visible_arrangements(user))
    return and_(live_tracks(), Track.arrangement_id.in_(piece))


def can_delete_piece(user: User) -> bool:
    """Deleting a whole piece removes it for everyone: admins only. (Any
    member may remove a part, as they may add one.)"""
    return user.role == UserRole.ADMIN


def contributable_setlists(user: User) -> Select:
    """Ids of setlists `user` may add to and reorder: their own, and those
    shared with them (directly or through a group) with contribute."""
    contribute = select(SetlistShare.setlist_id).where(
        SetlistShare.permission == SharePermission.CONTRIBUTE,
        or_(SetlistShare.user_id == user.id, SetlistShare.group_id.in_(_groups_of(user))),
    )
    return select(Setlist.id).where(
        Setlist.deleted_at.is_(None), or_(Setlist.owner_id == user.id, Setlist.id.in_(contribute))
    )


__all__ = [
    "can_delete_piece",
    "contributable_setlists",
    "setlist_paths",
    "visible_arrangements",
    "visible_parts",
    "visible_setlists",
]
