"""M0-R1 — Permintaan rusak harus ditolak dengan 4xx, bukan 500.

Respons 422 bawaan FastAPI menyalin nilai input ke jawaban; nilai NaN/Infinity
tidak bisa ditulis sebagai JSON, dan input bertingkat sangat dalam memicu
RecursionError. Keduanya dulu berakhir sebagai 500.
"""

import json

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from unittest.mock import patch
from pydantic import ValidationError


@pytest_asyncio.fixture
async def client_seeing_500(mock_collections):
    """Client lokal yang membiarkan exception menjadi respons 500."""
    for col in mock_collections.values():
        col.reset_mock()
        for attr in ("find_one", "find", "insert_one", "insert_many", "update_one", "delete_one", "count_documents"):
            method = getattr(col, attr, None)
            if method is not None:
                method.side_effect = None
                method.return_value = None
    with (
        patch("app.main.usrcollection", mock_collections["usr"]),
        patch("app.main.dccollection", mock_collections["dgr"]),
        patch("app.main.domcollection", mock_collections["dom"]),
        patch("app.main.aprcollection", mock_collections["apr"]),
        patch("app.core.verificator.usrcollection", mock_collections["usr"]),
        patch("app.core.verificator.dccollection", mock_collections["dgr"]),
    ):
        from app.main import app
        async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as ac:
            yield ac, mock_collections


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    from app.main import limiter

    limiter.reset()
    yield


@pytest.fixture
def auth_bypass(client):
    from app.main import app
    from app.core.verificator import token_verification, access_verification

    async def fake_user():
        return {"usr": "tester", "lvl": "admin", "sts": True, "tim": "tim_test"}

    async def fake_access(*args, **kwargs):
        return None

    app.dependency_overrides[token_verification] = fake_user
    app.dependency_overrides[access_verification] = fake_access
    yield
    app.dependency_overrides.clear()


def _base_contract():
    return {
        "standard_version": "1.0",
        "contract_number": "TEST_R1_001",
        "metadata": {
            "version": "1.0.0",
            "type": "dataset",
            "name": "Kontrak Test R1",
            "owner": "tim_test",
            "effective_date": "2024-01-01",
            "expiry_date": "2025-12-31",
            "description": {"purpose": "Test R1", "usage": "private"},
            "stakeholders": [
                {
                    "name": "Tim Sales",
                    "role": "consumer",
                    "email": "sales@test.com",
                    "date_in": "2024-01-01",
                }
            ],
            "sla": {
                "availability_start": 6,
                "availability_end": 18,
                "availability_unit": "h",
                "frequency": 4,
                "frequency_unit": "h",
            },
        },
        "model": [],
        "ports": [],
        "examples": {"type": None, "data": None},
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("raw_value", ["NaN", "Infinity", "-Infinity"])
async def test_M0_R1_login_raw_non_finite_number_is_4xx(client_seeing_500, raw_value):
    ac, _ = client_seeing_500
    body = '{"username": %s, "password": "x"}' % raw_value

    res = await ac.post(
        "/login",
        content=body,
        headers={"content-type": "application/json"},
    )

    assert res.status_code in (400, 422), (res.status_code, res.text)
    assert res.status_code != 500


@pytest.mark.asyncio
async def test_M0_R1_login_deeply_nested_json_is_4xx(client_seeing_500):
    ac, _ = client_seeing_500
    depth = 5000
    body = '{"username": ' + "[" * depth + "]" * depth + ', "password": "x"}'

    res = await ac.post(
        "/login",
        content=body,
        headers={"content-type": "application/json"},
    )

    assert res.status_code in (400, 422), (res.status_code, res.text)
    assert res.status_code != 500


@pytest.mark.asyncio
async def test_M0_R1_422_detail_shape_and_no_input_echo(client):
    ac, _ = client
    marker = "RAHASIA-MARKER-R1"
    res = await ac.post(
        "/login",
        json={"username": marker * 400, "password": "x"},
    )

    assert res.status_code == 422, res.text
    body = res.json()
    assert isinstance(body["detail"], list) and body["detail"]
    for item in body["detail"]:
        assert set(item.keys()) == {"type", "loc", "msg"}
        assert isinstance(item["loc"], list)
        assert isinstance(item["msg"], str)
    assert marker not in res.text


@pytest.mark.asyncio
async def test_M0_R1_422_for_nan_does_not_echo_input(client):
    ac, _ = client
    res = await ac.post(
        "/login",
        content='{"username": NaN, "password": "x"}',
        headers={"content-type": "application/json"},
    )

    assert res.status_code == 422, res.text
    for item in res.json()["detail"]:
        assert set(item.keys()) == {"type", "loc", "msg"}
        assert "input" not in item
        assert "ctx" not in item
    assert "NaN" not in res.text


@pytest.mark.asyncio
async def test_M0_R1_deep_json_has_safe_detail(client):
    ac, _ = client
    depth = 5000
    body = "[" * depth + "]" * depth

    res = await ac.post(
        "/login",
        content=body,
        headers={"content-type": "application/json"},
    )

    assert res.status_code in (400, 422), (res.status_code, res.text)
    detail = res.json()["detail"]
    if res.status_code == 400:
        assert isinstance(detail, str) and detail.strip()
    else:
        assert isinstance(detail, list)
        for item in detail:
            assert set(item.keys()) == {"type", "loc", "msg"}


@pytest.mark.asyncio
async def test_M0_R1_recursion_error_handler_returns_400():
    from app.main import app

    handler = app.exception_handlers.get(RecursionError)
    assert handler is not None
    response = await handler(None, RecursionError("too deep"))
    assert response.status_code == 400
    body = json.loads(response.body)
    assert isinstance(body["detail"], str) and body["detail"].strip()


@pytest.mark.asyncio
async def test_M0_R1_datacontract_add_retention_nan_is_422(client, auth_bypass):
    ac, mocks = client
    payload = _base_contract()
    payload["metadata"]["sla"]["retention"] = float("nan")
    body = json.dumps(payload)

    res = await ac.post(
        "/datacontract/add",
        content=body,
        headers={"content-type": "application/json"},
    )

    assert res.status_code == 422, res.text
    mocks["dgr"].insert_one.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["min_value", "max_value"])
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
async def test_M0_R1_catalog_rule_non_finite_bound_is_422(
    client, auth_bypass, field, bad
):
    ac, _ = client
    payload = {
        "code": "min_length",
        "label": "Panjang Minimum",
        "description": "Validasi panjang minimum field",
        "layer": "column",
        "dimension": "validity",
        "sentence_template": "Pastikan {column} minimal {n} karakter",
        "params": [
            {
                "key": "n",
                "label": "Karakter minimum",
                "type": "number",
                "required": True,
                field: bad,
            }
        ],
    }
    body = json.dumps(payload)

    res = await ac.post(
        "/catalog/rules",
        content=body,
        headers={"content-type": "application/json"},
    )

    assert res.status_code == 422, res.text


def test_M0_R1_rule_param_model_rejects_non_finite_bounds():
    from app.model.rule_catalog import RuleParam

    for field in ("min_value", "max_value"):
        for bad in (float("nan"), float("inf"), float("-inf")):
            with pytest.raises(ValidationError):
                RuleParam(
                    key="n",
                    label="Karakter minimum",
                    type="number",
                    **{field: bad},
                )
