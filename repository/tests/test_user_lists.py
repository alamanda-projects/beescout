"""
Tests untuk GET /user/lists: hanya dokumen user (type "user") yang
dikembalikan, bukan SA key yang tersimpan di koleksi yang sama (#183).
"""

from unittest.mock import AsyncMock, MagicMock

import pytest


def _cursor(docs):
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=docs)
    return cursor


def _matching_find(all_docs):
    """Tiru filter Mongo sederhana untuk query field eksak."""
    def _find(query, *args, **kwargs):
        matched = [
            doc for doc in all_docs
            if all(doc.get(key) == value for key, value in query.items())
        ]
        return _cursor(matched)
    return MagicMock(side_effect=_find)


def _admin_payload():
    return {
        "usr": "admin",
        "typ": "user",
        "lvl": "admin",
        "sts": True,
        "tim": "admin",
    }


@pytest.fixture
def override_admin(client):
    from app.main import app, require_admin

    async def fake_admin():
        return _admin_payload()

    app.dependency_overrides[require_admin] = fake_admin
    yield
    app.dependency_overrides.clear()


USER_DOCS = [
    {
        "username": "root",
        "name": "Root",
        "group_access": "root",
        "data_domain": "root",
        "is_active": True,
        "type": "user",
    },
    {
        "username": "budi",
        "name": "Budi",
        "group_access": "developer",
        "data_domain": "penjualan",
        "is_active": True,
        "type": "user",
    },
]

SA_DOC = {
    "client_id": "sa-rahasia",
    "private_key_sha256": "digest",
    "group_access": "admin",
    "data_domain": "penjualan",
    "is_active": True,
    "type": "sa",
}


@pytest.mark.asyncio
async def test_user_lists_query_filters_type_user(client, override_admin):
    ac, mocks = client
    mocks["usr"].find = _matching_find(USER_DOCS + [SA_DOC])

    res = await ac.get("/user/lists")

    assert res.status_code == 200, res.text
    query = mocks["usr"].find.call_args.args[0]
    assert query.get("type") == "user"


@pytest.mark.asyncio
async def test_user_lists_admin_does_not_receive_sa_documents(client, override_admin):
    ac, mocks = client
    mocks["usr"].find = _matching_find(USER_DOCS + [SA_DOC])

    res = await ac.get("/user/lists")

    assert res.status_code == 200, res.text
    assert res.json() == USER_DOCS
    assert all(doc.get("client_id") != SA_DOC["client_id"] for doc in res.json())
