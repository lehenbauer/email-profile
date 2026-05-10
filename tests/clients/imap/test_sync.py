from dataclasses import dataclass
from unittest.mock import Mock, patch

from email_profile.clients.imap.fetch import F
from email_profile.clients.imap.sync import Sync


class FakeStorage:
    def __init__(
        self,
        *,
        ids: set[str] | None = None,
        uids: set[str] | None = None,
    ) -> None:
        self._ids = ids or set()
        self._uids = uids or set()
        self.saved = []

    def ids(self, mailbox=None):  # noqa: ANN001, ANN201
        return set(self._ids)

    def uids(self, mailbox):  # noqa: ANN001, ANN201
        return set(self._uids)

    def save(self, raw):  # noqa: ANN001, ANN201
        self.saved.append(raw)
        return True

    def get(self, message_id):  # noqa: ANN001, ANN201
        return None


@dataclass
class FakeEntry:
    uid: str
    message_id: str
    flags: str = ""

    def text(self) -> str:
        return f"Message-ID: {self.message_id}\r\n\r\nbody"


class FakeMailbox:
    name = "INBOX"
    _client = object()

    def __init__(self, uids: list[str]) -> None:
        self._uids = uids

    def where(self):
        return Mock(uids=lambda: self._uids)


def test_sync_downloads_uid_when_header_message_id_is_missing() -> None:
    storage = FakeStorage(ids={"<already@example.com>"})
    mailbox = FakeMailbox(["1", "2"])
    seen_uids = []

    def parsed(self, uids):  # noqa: ANN001, ANN202
        seen_uids.extend(uids)
        yield FakeEntry(uid="2", message_id="<hash-for-missing-header>")

    with (
        patch(
            "email_profile.clients.imap.sync.Fetch.fetch_message_ids",
            return_value={"1": "<already@example.com>"},
        ),
        patch("email_profile.clients.imap.sync.Fetch.parsed", parsed),
    ):
        result = Sync(session=Mock()).sync(mailbox, storage)

    assert seen_uids == ["2"]
    assert result.inserted == 1
    assert result.skipped == 1
    assert storage.saved[0].uid == "2"


def test_sync_skips_missing_header_message_id_when_uid_is_already_stored() -> None:
    storage = FakeStorage(ids={"<already@example.com>"}, uids={"2"})
    mailbox = FakeMailbox(["1", "2"])

    with patch(
        "email_profile.clients.imap.sync.Fetch.fetch_message_ids",
        return_value={"1": "<already@example.com>"},
    ):
        result = Sync(session=Mock()).sync(mailbox, storage)

    assert result.inserted == 0
    assert result.skipped == 2
    assert storage.saved == []


def test_sync_fetches_messages_without_setting_seen() -> None:
    storage = FakeStorage()
    mailbox = FakeMailbox(["1"])
    specs = []

    def parsed(self, uids):  # noqa: ANN001, ANN202
        specs.append(self._spec)
        yield FakeEntry(uid="1", message_id="<new@example.com>")

    with (
        patch(
            "email_profile.clients.imap.sync.Fetch.fetch_message_ids",
            return_value={"1": "<new@example.com>"},
        ),
        patch("email_profile.clients.imap.sync.Fetch.parsed", parsed),
    ):
        result = Sync(session=Mock()).sync(mailbox, storage)

    assert result.inserted == 1
    assert specs == [(F.body_peek() + F.flags()).mount()]
    assert "RFC822" not in specs[0]
