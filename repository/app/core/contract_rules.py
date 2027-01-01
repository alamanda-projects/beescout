"""Aturan nilai kontrak saat tulis (#184 / ADR-0008).

Ketat saat menulis, longgar saat membaca: model Pydantic tetap longgar agar
kontrak lama tetap bisa dibaca, sedangkan nilai enum/rentang/tanggal/kolom
diperiksa lewat `contract_value_errors(contract)` di jalur tulis.
"""

from datetime import date, datetime
from typing import List, get_args
import re

from app.model.all import All
from app.model.rule_catalog import DIMENSION_TYPES

CONTRACT_TYPES = (
    "CSV",
    "JSON",
    "Table",
    "BigQuery View",
    "dataset",
    "api",
    "stream",
    "report",
    "model",
)
CONSUMPTION_MODES = ("Analytical", "Operational")
QUALITY_DIMENSIONS = get_args(DIMENSION_TYPES)
QUALITY_SEVERITIES = ("low", "medium", "high")
QUALITY_IMPACTS = ("operational", "financial", "regulatory", "reputational")
SLA_AVAILABILITY_UNITS = ("h", "d")
SLA_FREQUENCY_UNITS = ("m", "h", "d")
RETENTION_UNIT_MAX = {
    "tahun": 100,
    "y": 100,
    "bulan": 1200,
    "m": 1200,
    "pekan": 5218,
    "w": 5218,
    "hari": 36525,
    "d": 36525,
    "jam": 876600,
    "h": 876600,
}
STAKEHOLDER_ROLES = (
    "owner",
    "producer",
    "consumer",
    "reviewer",
)
LEGACY_STAKEHOLDER_ROLES = (
    "engineer",
    "analyst",
    "architect",
    "steward",
)

_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ].*)?$")


def _is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _parse_iso_date(value):
    """Tanggal bagian depan dari string ISO; None bila tidak valid."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    match = _ISO_DATE_RE.match(value)
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    try:
        parsed = date(year, month, day)
        if match.group(0) != value or len(value) > 10:
            # Validasi bagian waktu juga bila ada (mis. datetime ISO).
            datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed
    except ValueError:
        return None


def _enum_error(field: str, value, allowed, extra: str = "") -> dict:
    suffix = f" {extra}" if extra else ""
    return {
        "field": field,
        "message": (
            f"'{value}' tidak valid — gunakan: "
            f"{' | '.join(allowed)}{suffix}."
        ),
    }


def _quality_errors(prefix: str, quality) -> List[dict]:
    errors: List[dict] = []
    for index, item in enumerate(quality or []):
        if item is None:
            continue
        base = f"{prefix}[{index}]"

        dimension = getattr(item, "dimension", None)
        if not _is_blank(dimension) and dimension not in QUALITY_DIMENSIONS:
            errors.append(_enum_error(
                f"{base}.dimension", dimension, QUALITY_DIMENSIONS,
            ))

        severity = getattr(item, "severity", None)
        if not _is_blank(severity) and severity not in QUALITY_SEVERITIES:
            errors.append(_enum_error(
                f"{base}.severity", severity, QUALITY_SEVERITIES,
            ))

        impact = getattr(item, "impact", None)
        if not _is_blank(impact) and impact not in QUALITY_IMPACTS:
            errors.append(_enum_error(
                f"{base}.impact", impact, QUALITY_IMPACTS,
            ))
    return errors


def contract_value_errors(contract: All, tolerated_roles=()) -> List[dict]:
    """Kumpulkan semua pelanggaran nilai kontrak sebagai [{field, message}].

    `tolerated_roles` berisi peran lama yang sudah tersimpan di kontrak
    (hanya dipakai jalur update, #114).
    """
    errors: List[dict] = []
    metadata = getattr(contract, "metadata", None)
    if metadata is None:
        return errors

    contract_type = getattr(metadata, "type", None)
    if _is_blank(contract_type) or contract_type not in CONTRACT_TYPES:
        errors.append(_enum_error("metadata.type", contract_type, CONTRACT_TYPES))

    mode = getattr(metadata, "consumption_mode", None)
    if not _is_blank(mode) and mode not in CONSUMPTION_MODES:
        errors.append(_enum_error(
            "metadata.consumption_mode", mode, CONSUMPTION_MODES,
        ))

    errors.extend(_quality_errors("metadata.quality", getattr(metadata, "quality", None)))

    sla = getattr(metadata, "sla", None)
    if sla is not None:
        availability_unit = getattr(sla, "availability_unit", None)
        if (not _is_blank(availability_unit)
                and availability_unit not in SLA_AVAILABILITY_UNITS):
            errors.append(_enum_error(
                "metadata.sla.availability_unit",
                availability_unit,
                SLA_AVAILABILITY_UNITS,
            ))

        frequency_unit = getattr(sla, "frequency_unit", None)
        if (not _is_blank(frequency_unit)
                and frequency_unit not in SLA_FREQUENCY_UNITS):
            errors.append(_enum_error(
                "metadata.sla.frequency_unit",
                frequency_unit,
                SLA_FREQUENCY_UNITS,
            ))

        for field_name in ("availability_start", "availability_end", "frequency"):
            value = getattr(sla, field_name, None)
            if value is not None and value < 0:
                errors.append({
                    "field": f"metadata.sla.{field_name}",
                    "message": (
                        f"nilai {value} tidak boleh negatif — "
                        "gunakan angka 0 atau lebih."
                    ),
                })

        retention_unit = getattr(sla, "retention_unit", None)
        if not _is_blank(retention_unit) and retention_unit not in RETENTION_UNIT_MAX:
            errors.append(_enum_error(
                "metadata.sla.retention_unit",
                retention_unit,
                tuple(RETENTION_UNIT_MAX.keys()),
                extra="(singkatan: y=tahun, m=bulan, w=pekan, d=hari, h=jam)",
            ))

        retention = getattr(sla, "retention", None)
        if retention is not None:
            if _is_blank(retention_unit):
                max_retention = 100
                unit_label = "tanpa unit"
            elif retention_unit in RETENTION_UNIT_MAX:
                max_retention = RETENTION_UNIT_MAX[retention_unit]
                unit_label = str(retention_unit)
            else:
                max_retention = None
                unit_label = str(retention_unit)
            if retention < 0 or (max_retention is not None and retention > max_retention):
                allowed_text = (
                    f"0 sampai {max_retention}"
                    if max_retention is not None
                    else "0 atau lebih"
                )
                errors.append({
                    "field": "metadata.sla.retention",
                    "message": (
                        f"nilai {retention} di luar rentang — "
                        f"gunakan {allowed_text} ({unit_label})."
                    ),
                })

    effective_raw = getattr(metadata, "effective_date", None)
    expiry_raw = getattr(metadata, "expiry_date", None)
    effective_date = None
    expiry_date = None
    if not _is_blank(effective_raw):
        effective_date = _parse_iso_date(effective_raw)
        if effective_date is None:
            errors.append({
                "field": "metadata.effective_date",
                "message": (
                    f"'{effective_raw}' bukan tanggal ISO yang valid — "
                    "gunakan format YYYY-MM-DD atau datetime ISO."
                ),
            })
    if not _is_blank(expiry_raw):
        expiry_date = _parse_iso_date(expiry_raw)
        if expiry_date is None:
            errors.append({
                "field": "metadata.expiry_date",
                "message": (
                    f"'{expiry_raw}' bukan tanggal ISO yang valid — "
                    "gunakan format YYYY-MM-DD atau datetime ISO."
                ),
            })
    if (effective_date is not None and expiry_date is not None
            and expiry_date < effective_date):
        errors.append({
            "field": "metadata.expiry_date",
            "message": (
                f"({expiry_raw}) tidak boleh sebelum "
                f"metadata.effective_date ({effective_raw})."
            ),
        })

    for index, stakeholder in enumerate(getattr(metadata, "stakeholders", None) or []):
        if stakeholder is None:
            continue
        base = f"metadata.stakeholders[{index}]"

        role = getattr(stakeholder, "role", None)
        if role not in STAKEHOLDER_ROLES and role not in tolerated_roles:
            errors.append(_enum_error(f"{base}.role", role, STAKEHOLDER_ROLES))

        date_in_raw = getattr(stakeholder, "date_in", None)
        date_out_raw = getattr(stakeholder, "date_out", None)
        date_in = None
        date_out = None
        if not _is_blank(date_in_raw):
            date_in = _parse_iso_date(date_in_raw)
            if date_in is None:
                errors.append({
                    "field": f"{base}.date_in",
                    "message": (
                        f"'{date_in_raw}' bukan tanggal ISO yang valid — "
                        "gunakan format YYYY-MM-DD atau datetime ISO."
                    ),
                })
        if not _is_blank(date_out_raw):
            date_out = _parse_iso_date(date_out_raw)
            if date_out is None:
                errors.append({
                    "field": f"{base}.date_out",
                    "message": (
                        f"'{date_out_raw}' bukan tanggal ISO yang valid — "
                        "gunakan format YYYY-MM-DD atau datetime ISO."
                    ),
                })
        if date_in is not None and date_out is not None and date_out < date_in:
            errors.append({
                "field": f"{base}.date_out",
                "message": (
                    f"({date_out_raw}) tidak boleh sebelum "
                    f"{base}.date_in ({date_in_raw})."
                ),
            })

    seen_columns = {}
    for index, column in enumerate(getattr(contract, "model", None) or []):
        if column is None:
            continue
        raw_name = getattr(column, "column", None)
        normalized = (raw_name or "").strip()
        if not normalized:
            errors.append({
                "field": f"model[{index}].column",
                "message": "tidak boleh kosong.",
            })
            continue
        key = normalized.casefold()
        if key in seen_columns:
            first_index, first_name = seen_columns[key]
            errors.append({
                "field": f"model[{index}].column",
                "message": (
                    f"'{raw_name}' duplikat dengan "
                    f"model[{first_index}].column '{first_name}' — nama kolom harus "
                    "unik (tanpa membedakan huruf besar/kecil dan spasi tepi)."
                ),
            })
        else:
            seen_columns[key] = (index, raw_name)

        errors.extend(_quality_errors(
            f"model[{index}].quality",
            getattr(column, "quality", None),
        ))

    return errors
