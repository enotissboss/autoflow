"""Jira и файлы (TZ-controls, этап 8): поиск карточек, комментарии, вложения, «Прочитать таблицу
из файла».

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import importlib.util
import io
import json
import sys
import types
import unittest
import zipfile
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError, HttpReply  # noqa: E402
from allautimize.application.blocks.data.files import parse_table  # noqa: E402
from allautimize.application.blocks.jira.api import download, text_of  # noqa: E402
from allautimize.application.blocks.jira.blocks import issue_key  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.services.credential_types import JiraData  # noqa: E402

REGISTRY = default_registry()
JIRA = str(uuid4())
DC = {"url": "https://jira.example.ru", "token": "x" * 30, "email": ""}
CLOUD = {"url": "https://acme.atlassian.net", "token": "y" * 30, "email": "me@acme.io"}


def _reply(body: Any, status: int = 200) -> HttpReply:
    return HttpReply(status=status, content=json.dumps(body).encode())


def _ctx(data: dict[str, Any], replies: list[HttpReply]) -> tuple[Any, Any]:
    http = MagicMock(request=AsyncMock(side_effect=replies))
    ctx = MagicMock(http=AsyncMock(return_value=http), credential=AsyncMock(return_value=data))
    return ctx, http


def _run(type_: str, ctx: Any, **settings: Any) -> Any:
    block = REGISTRY.get(type_, 1)
    return asyncio.run(block.run(block.parse_settings(settings), ctx))


def _issue(key: str) -> dict[str, Any]:
    return {
        "key": key,
        "fields": {
            "summary": "Привязка реферала",
            "status": {"name": "В работе"},
            "assignee": {"displayName": "Иван"},
            "description": "Описание *wiki*",
            "attachment": [
                {"id": "1", "filename": "scan.png", "mimeType": "image/png", "size": 10,
                 "content": "https://jira.example.ru/secure/attachment/1/scan.png"},
                {"id": "2", "filename": "rows.xlsx", "mimeType": "application/vnd.ms-excel",
                 "size": 20, "content": "https://jira.example.ru/secure/attachment/2/rows.xlsx"},
            ],
            "customfield_10105": {"value": "Привязка реферала"},
        },
    }


class JiraTest(unittest.TestCase):
    def test_search_data_center_pages(self) -> None:
        ctx, http = _ctx(
            DC,
            [
                _reply({"issues": [_issue("PSD-1"), _issue("PSD-2")], "total": 3}),
                _reply({"issues": [_issue("PSD-3")], "total": 3}),
            ],
        )
        result = _run(
            "jira.search", ctx, credential_id=JIRA, jql="project = PSD", fields=["customfield_10105"]
        )
        self.assertEqual((result.port, result.output.keys), ("found", ["PSD-1", "PSD-2", "PSD-3"]))
        issue = result.output.issues[0]
        self.assertEqual((issue["status"], issue["assignee"], issue["images_count"]), ("В работе", "Иван", 1))
        self.assertEqual(issue["fields"], {"customfield_10105": "Привязка реферала"})
        self.assertEqual(issue["url"], "https://jira.example.ru/browse/PSD-1")
        first = http.request.await_args_list[0]
        self.assertTrue(first.args[1].endswith("/rest/api/2/search"))
        self.assertEqual(first.kwargs["headers"]["Authorization"], "Bearer " + "x" * 30)
        self.assertEqual(first.kwargs["allowed_host"], "jira.example.ru")
        self.assertEqual(json.loads(http.request.await_args_list[1].kwargs["content"])["startAt"], 2)

    def test_search_cloud_and_errors(self) -> None:
        ctx, http = _ctx(
            CLOUD,
            [
                _reply({"issues": [_issue("A-1")], "nextPageToken": "t2", "isLast": False}),
                _reply({"issues": [_issue("A-2")], "isLast": True}),
            ],
        )
        out = _run("jira.search", ctx, credential_id=JIRA, jql="project = A").output
        self.assertEqual(out.keys, ["A-1", "A-2"])
        second = http.request.await_args_list[1]
        self.assertTrue(second.args[1].endswith("/rest/api/3/search/jql"))
        self.assertEqual(json.loads(second.kwargs["content"])["nextPageToken"], "t2")
        self.assertTrue(second.kwargs["headers"]["Authorization"].startswith("Basic "))
        ctx, _ = _ctx(DC, [_reply({"errorMessages": ["Поле «x» не существует"]}, 400)])
        with self.assertRaises(FatalError) as caught:
            _run("jira.search", ctx, credential_id=JIRA, jql="x = 1")
        self.assertIn("не существует", caught.exception.message)
        ctx, _ = _ctx(DC, [_reply({"issues": [], "total": 0})])
        self.assertEqual(_run("jira.search", ctx, credential_id=JIRA, jql="x").port, "not_found")

    def test_comments_wiki_and_adf(self) -> None:
        adf = {"type": "doc", "content": [{"type": "paragraph", "content": [
            {"type": "text", "text": "Готово, "}, {"type": "mention", "attrs": {"text": "@Пётр"}}]}]}
        ctx, http = _ctx(DC, [_reply({"comments": [
            {"author": {"displayName": "Иван"}, "body": "Первый", "created": "2026-10-27"},
            {"author": {"displayName": "Пётр"}, "body": adf, "created": "2026-10-28"},
            {"author": {}, "body": "  "},
        ]})])
        out = _run("jira.comments", ctx, credential_id=JIRA, issue="https://jira.example.ru/browse/psd-7").output
        self.assertEqual((out.count, out.last), (2, "Готово, @Пётр"))
        self.assertEqual(out.text, "Первый\nГотово, @Пётр")
        self.assertIn("/rest/api/2/issue/PSD-7/comment", http.request.await_args.args[1])

    def test_attachments_and_download(self) -> None:
        ctx, _ = _ctx(DC, [_reply(_issue("PSD-1"))])
        out = _run("jira.attachments", ctx, credential_id=JIRA, issue="PSD-1", kind="tables").output
        self.assertEqual([a["filename"] for a in out.attachments], ["rows.xlsx"])
        http = MagicMock(request=AsyncMock(return_value=HttpReply(200, content=b"data")))
        self.assertEqual(asyncio.run(download(http, DC, "https://jira.example.ru/secure/attachment/2/x")), b"data")
        with self.assertRaises(FatalError):  # the token never goes to another site
            asyncio.run(download(http, DC, "https://evil.example.com/secure/attachment/2/x"))
        with self.assertRaises(FatalError):
            issue_key("нет ключа")

    def test_credential_data(self) -> None:
        data = JiraData.model_validate({"url": "jira.example.ru/", "token": "z" * 20})
        self.assertEqual(data.url, "https://jira.example.ru")
        with self.assertRaises(ValueError):
            JiraData.model_validate({"url": "https://a.b", "token": "z" * 20, "email": "nope"})
        self.assertEqual(text_of(None), "")


class ReadTableTest(unittest.TestCase):
    def test_csv_semicolon_cp1251(self) -> None:
        content = "Кошелёк;Сумма\nTA;1200\n\nTB;300,5\n".encode("cp1251")
        rows, columns, truncated = parse_table(content, "csv", header=True)
        self.assertEqual(columns, ["Кошелёк", "Сумма"])
        self.assertEqual(rows, [{"Кошелёк": "TA", "Сумма": "1200"}, {"Кошелёк": "TB", "Сумма": "300,5"}])
        self.assertFalse(truncated)

    def test_without_header_txt_and_limit(self) -> None:
        rows, _, _ = parse_table(b"a,b\nc,d,e\n", "csv", header=False)
        self.assertEqual(rows[1], {"1": "c", "2": "d", "3": "e"})
        rows, columns, _ = parse_table("строка 1\n\nстрока 2".encode(), "txt", header=True)
        self.assertEqual((rows, columns), ([{"text": "строка 1"}, {"text": "строка 2"}], ["text"]))
        big = ("n\n" + "1\n" * 5001).encode()
        rows, _, truncated = parse_table(big, "csv", header=True)
        self.assertEqual((len(rows), truncated), (5000, True))

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "openpyxl is not installed")
    def test_xlsx(self) -> None:
        import openpyxl

        book = openpyxl.Workbook()
        page = book.active
        page.append(["Кошелёк", "Сумма"])
        page.append(["TA", 1200.0])
        buffer = io.BytesIO()
        book.save(buffer)
        rows, columns, _ = parse_table(buffer.getvalue(), "xlsx", header=True)
        self.assertEqual(rows, [{"Кошелёк": "TA", "Сумма": 1200}])

    def test_bad_files(self) -> None:
        rows, columns, _ = parse_table(b"a;a;\n1;2;3\n", "csv", header=True)
        self.assertEqual((columns, rows[0]), (["a", "a (2)"], {"a": "1", "a (2)": "2", "3": "3"}))
        with self.assertRaises(FatalError):  # a field longer than the CSV limit
            parse_table(b'a\n"' + b"x" * 200_000 + b'"\n', "csv", header=True)
        dtd = io.BytesIO()
        with zipfile.ZipFile(dtd, "w") as book:
            book.writestr("xl/workbook.xml", '<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><x/>')
        with self.assertRaises(FatalError) as caught:  # XXE / billion laughs
            parse_table(dtd.getvalue(), "xlsx", header=True)
        self.assertIn("DTD", caught.exception.message)
        bomb = io.BytesIO()
        with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as book:
            book.writestr("xl/sharedStrings.xml", b"<a>" + b"0" * (101 * 1024 * 1024) + b"</a>")
        with self.assertRaises(FatalError):  # a ZIP bomb
            parse_table(bomb.getvalue(), "xlsx", header=True)
        with self.assertRaises(FatalError):
            parse_table(b"not a zip", "xlsx", header=True)

    def test_block_from_jira_and_telegram(self) -> None:
        ctx, http = _ctx(DC, [HttpReply(200, content="a;b\n1;2\n".encode())])
        out = _run(
            "file.read_table",
            ctx,
            source="jira",
            url="https://jira.example.ru/secure/attachment/2/rows.csv",
            jira_credential_id=JIRA,
        ).output
        self.assertEqual((out.rows, out.format), ([{"a": "1", "b": "2"}], "csv"))
        ctx = MagicMock(download_telegram_file=AsyncMock(return_value=b"x\ny\n"))
        out = _run("file.read_table", ctx, file_id="F1", filename="list.txt").output
        self.assertEqual(out.count, 2)
        with self.assertRaises(FatalError):
            _run("file.read_table", MagicMock(), source="telegram")


if __name__ == "__main__":
    unittest.main()
