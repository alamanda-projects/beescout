# # # =======================
# # # Project : BeeScout Repository
# # # Author  : Alamanda Team
# # # File    : app/model/display.py
# # # Function: Displaying model data
# # # =======================

import logging

from fastapi import HTTPException
from pydantic import ValidationError
from app.model.all import *
# from app.model.dbschema import *
from app.core.connection import database, col_dgr
from app.info.app_info import dc_404

dccollection = database[col_dgr]
dc_404_notfound = HTTPException(status_code=404, detail=dc_404)
logger = logging.getLogger("beescout")


async def _display_documents(model_cls, contract_number: str = None):
    """Baca dokumen lalu validasi dengan model. Dokumen rusak tidak 500."""
    query = {}
    if contract_number:
        query["contract_number"] = contract_number
        dcfilter = await dccollection.find(query).to_list(None)
    else:
        dcfilter = await dccollection.find().to_list(None)

    if not dcfilter:
        raise dc_404_notfound

    result = []
    for doc in dcfilter:
        try:
            result.append(model_cls(**doc))
        except (ValidationError, TypeError) as exc:
            raw_cn = doc.get("contract_number") if isinstance(doc, dict) else None
            cn = raw_cn or contract_number or "<unknown>"
            if contract_number:
                raise HTTPException(
                    status_code=422,
                    detail=f"Kontrak '{cn}' rusak atau tidak sesuai skema kontrak.",
                )
            logger.warning(
                "Kontrak %s rusak/tidak sesuai skema — dilewati saat membaca daftar: %s",
                cn, exc,
            )
    return result


async def display_all(contract_number: str = None):
    return await _display_documents(All, contract_number)


async def display_metadata(contract_number: str = None):
    return await _display_documents(Metadatas, contract_number)


async def display_model(contract_number: str = None):
    return await _display_documents(Models, contract_number)


async def display_ports(contract_number: str = None):
    return await _display_documents(Ports, contract_number)


async def display_examples(contract_number: str = None):
    return await _display_documents(Examples, contract_number)


async def display_dbtschema(contract_number: str = None):
    return await _display_documents(Dbtschema, contract_number)
