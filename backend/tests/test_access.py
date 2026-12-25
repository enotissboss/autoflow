"""Rights in groups (ТЗ «многопользовательский режим»): a viewer does not edit, a stranger sees nothing.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

try:  # without .env the real settings do not load
    import allautimize.core.settings  # noqa: F401
except Exception:  # pragma: no cover - depends on the environment
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.models.db.automations import Automation  # noqa: E402
from allautimize.application.models.db.groups import Group, GroupRole  # noqa: E402
from allautimize.application.models.db.users import User  # noqa: E402
from allautimize.application.services.access import AccessService, Need, can  # noqa: E402
from allautimize.application.services.groups import GroupService, hash_token  # noqa: E402
from allautimize.core.models.exceptions.base import ConflictError, ForbiddenError  # noqa: E402
from allautimize.core.models.exceptions.repository import EmptyResult  # noqa: E402

NOW = datetime.now(UTC)


def user(role: str = "user", admin_mode: bool = False) -> User:
    return User.model_validate(
        {
            "admin_mode": admin_mode,
            "id": uuid4(),
            "telegram_id": 1,
            "username": None,
            "name": "Анна",
            "role": role,
            "status": "active",
            "created_at": NOW,
            "last_login_at": NOW,
            "decided_at": None,
            "decided_by": None,
        }
    )


def automation(group_id=None, owner_id=None) -> Automation:  # type: ignore[no-untyped-def]
    return Automation.model_validate(
        {
            "id": uuid4(),
            "owner_id": owner_id or uuid4(),
            "group_id": group_id,
            "name": "Схема",
            "description": "",
            "status": "inactive",
            "draft_graph": {},
            "draft_revision": 0,
            "draft_updated_at": NOW,
            "active_version": None,
            "latest_version": None,
            "published_revision": None,
            "created_at": NOW,
            "updated_at": NOW,
        }
    )


def group(my_role: GroupRole | None) -> Group:
    return Group.model_validate(
        {
            "id": uuid4(),
            "name": "Отдел",
            "description": "",
            "owner_id": uuid4(),
            "owner_name": "Борис",
            "pending_owner_id": None,
            "notify_publish": True,
            "members_count": 3,
            "my_role": my_role,
            "created_at": NOW,
            "updated_at": NOW,
        }
    )


class RolesTest(unittest.TestCase):
    def test_rank(self) -> None:
        self.assertTrue(can(GroupRole.VIEWER, Need.READ))
        self.assertFalse(can(GroupRole.VIEWER, Need.EDIT))
        self.assertTrue(can(GroupRole.EDITOR, Need.EDIT))
        self.assertFalse(can(GroupRole.EDITOR, Need.OWN))
        self.assertTrue(can(GroupRole.OWNER, Need.OWN))
        self.assertFalse(can(None, Need.READ))


class AccessServiceTest(unittest.IsolatedAsyncioTestCase):
    def service(self, row: Automation, role: GroupRole | None) -> AccessService:
        automations = MagicMock(get=AsyncMock(return_value=row))
        groups = MagicMock(role_of=AsyncMock(return_value=role))
        return AccessService(automations, groups)

    async def test_viewer_reads_but_does_not_edit(self) -> None:
        access = self.service(automation(uuid4()), GroupRole.VIEWER)
        row = await access.automation(user(), uuid4(), Need.READ)
        self.assertEqual(row.my_role, "viewer")
        with self.assertRaises(ForbiddenError):
            await access.automation(user(), uuid4(), Need.EDIT)

    async def test_editor_does_not_delete(self) -> None:
        access = self.service(automation(uuid4()), GroupRole.EDITOR)
        self.assertEqual((await access.automation(user(), uuid4(), Need.EDIT)).my_role, "editor")
        with self.assertRaises(ForbiddenError):
            await access.automation(user(), uuid4(), Need.OWN)

    async def test_personal_is_owner(self) -> None:
        me = user()
        access = self.service(automation(owner_id=me.id), None)
        self.assertEqual((await access.automation(me, uuid4(), Need.OWN)).my_role, "owner")

    async def test_admin_mode_edits_and_deletes_another_persons(self) -> None:
        # ТЗ «удобство», п. 2: в режиме админа чужое — как редактор, удалить можно (схема в архив).
        access = self.service(automation(), None)
        admin = user("admin", admin_mode=True)
        self.assertEqual((await access.automation(admin, uuid4(), Need.EDIT)).my_role, "editor")
        self.assertEqual((await access.automation(admin, uuid4(), Need.OWN)).my_role, "editor")

    async def test_stranger_does_not_see(self) -> None:
        automations = MagicMock(get=AsyncMock(side_effect=EmptyResult))
        access = AccessService(automations, MagicMock())
        with self.assertRaises(EmptyResult):
            await access.automation(user(), uuid4(), Need.READ)

    async def test_scope(self) -> None:
        someone = user()
        self.assertEqual(AccessService.scope(someone), someone.id)
        # Без режима администратора админ — обычный пользователь.
        admin = user("admin")
        self.assertEqual(AccessService.scope(admin), admin.id)
        self.assertIsNone(AccessService.scope(user("admin", admin_mode=True)))
        self.assertIsNone(AccessService.scope(user("superadmin", admin_mode=True)))

    async def test_group_of_stranger_is_404_admin_mode_is_editor(self) -> None:
        groups = MagicMock(get=AsyncMock(return_value=group(None)))
        access = AccessService(MagicMock(), groups)
        with self.assertRaises(EmptyResult):
            await access.group(user(), uuid4(), Need.READ)
        with self.assertRaises(EmptyResult):  # админ без режима — как все
            await access.group(user("admin"), uuid4(), Need.READ)
        admin = user("admin", admin_mode=True)
        seen = await access.group(admin, uuid4(), Need.EDIT)
        self.assertEqual((seen.my_role, seen.is_member), (GroupRole.EDITOR, False))
        with self.assertRaises(ForbiddenError):  # владеет группой только её владелец
            await access.group(admin, uuid4(), Need.OWN)


class GroupServiceTest(unittest.IsolatedAsyncioTestCase):
    def service(self, my_role: GroupRole) -> tuple[GroupService, MagicMock]:
        groups = MagicMock(
            get=AsyncMock(return_value=group(my_role)),
            create_invite=AsyncMock(return_value=MagicMock(id=uuid4())),
            remove_member=AsyncMock(),
        )
        access = AccessService(MagicMock(), groups)
        audit = MagicMock(add=AsyncMock())
        signals = MagicMock(members_changed=AsyncMock(), automation_deleted=AsyncMock())
        return GroupService(groups, MagicMock(), audit, access, MagicMock(), signals), groups

    async def test_only_owner_invites_and_token_is_hashed(self) -> None:
        service, groups = self.service(GroupRole.EDITOR)
        with self.assertRaises(ForbiddenError):
            await service.create_invite(user(), uuid4(), GroupRole.VIEWER, 1)
        service, groups = self.service(GroupRole.OWNER)
        _, token = await service.create_invite(user(), uuid4(), GroupRole.VIEWER, 1)
        stored_hash = groups.create_invite.await_args.args[1]
        self.assertEqual(stored_hash, hash_token(token))
        self.assertNotIn(token, str(groups.create_invite.await_args))

    async def test_owner_cannot_leave(self) -> None:
        service, _ = self.service(GroupRole.OWNER)
        me = user()
        with self.assertRaises(ConflictError):
            await service.remove_member(me, uuid4(), me.id)

    async def test_viewer_cannot_exclude_others(self) -> None:
        service, groups = self.service(GroupRole.VIEWER)
        with self.assertRaises(ForbiddenError):
            await service.remove_member(user(), uuid4(), uuid4())
        groups.remove_member.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
