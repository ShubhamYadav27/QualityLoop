"""Unit tests for M3 identifier normalization and strict Pydantic request validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.normalization import (
    PART_CATEGORY_MAX_LENGTH,
    PART_SKU_MAX_LENGTH,
    VEHICLE_CODE_MAX_LENGTH,
    VENDOR_CODE_MAX_LENGTH,
    normalize_code,
    normalize_registration_no,
    normalize_vin_or_chassis,
    parse_registration_no,
    parse_vin_or_chassis,
)
from app.schemas.parts import PartCreateRequest, PartUpdateRequest
from app.schemas.vehicles import VehicleCreateRequest, VehicleRegistrationCreateRequest
from app.schemas.vendors import VendorCreateRequest, VendorUpdateRequest


def test_registration_number_normalization_rules() -> None:
    display, norm = parse_registration_no("  ka-01  ab 1234  ")
    assert display == "ka-01  ab 1234"
    assert norm == "KA01AB1234"
    assert normalize_registration_no("mh12-de-9999") == "MH12DE9999"
    assert normalize_registration_no("A" * 32) == "A" * 32

    for invalid in (
        "",
        "   ",
        "---",
        " - - ",
        "KA_01_AB",
        "KA/01/AB",
        "KA01.AB",
        "KA01*AB",
        "KA01\nAB",
        "ÀB1234",
        "KA01²",
        "१२३४",
        "A" * 33,
    ):
        with pytest.raises(ValueError):
            parse_registration_no(invalid)


def test_vin_or_chassis_normalization_without_17_char_constraint() -> None:
    # Both shorter and longer synthetic/chassis identifiers up to 64 chars are accepted
    short_disp, short_norm = parse_vin_or_chassis(" chs-99 1a ")
    assert short_disp == "chs-99 1a"
    assert short_norm == "CHS991A"
    assert normalize_vin_or_chassis("1hgcm82633a004352") == "1HGCM82633A004352"
    assert normalize_vin_or_chassis("X" * 64) == "X" * 64

    for invalid in ("", "   ", "---", "VIN/123", "VIN_123", "À123", "X" * 65):
        with pytest.raises(ValueError):
            parse_vin_or_chassis(invalid)


def test_catalog_code_and_category_normalization_preserves_punctuation() -> None:
    assert (
        normalize_code(
            "  veh_01-b  ", field_label="Vehicle code", max_length=VEHICLE_CODE_MAX_LENGTH
        )
        == "VEH_01-B"
    )
    assert (
        normalize_code(" vnd-01.in ", field_label="Vendor code", max_length=VENDOR_CODE_MAX_LENGTH)
        == "VND-01.IN"
    )
    assert (
        normalize_code(" sku/09-a ", field_label="Part SKU", max_length=PART_SKU_MAX_LENGTH)
        == "SKU/09-A"
    )
    assert (
        normalize_code(
            " brake_system ", field_label="Part category", max_length=PART_CATEGORY_MAX_LENGTH
        )
        == "BRAKE_SYSTEM"
    )

    for bad in ("", "   ", "BAD\x00CODE", "BAD\nCODE"):
        with pytest.raises(ValueError):
            normalize_code(bad, field_label="Code", max_length=40)

    with pytest.raises(ValueError):
        normalize_code("A" * 41, field_label="Vehicle code", max_length=VEHICLE_CODE_MAX_LENGTH)


def test_m3_request_schemas_forbid_spoofed_and_server_managed_fields() -> None:
    with pytest.raises(ValidationError):
        VehicleCreateRequest.model_validate(
            {"vehicle_code": "VEH-1", "registration_no": "KA01AB1234"}
        )

    with pytest.raises(ValidationError):
        VehicleCreateRequest.model_validate(
            {"vehicle_code": "VEH-1", "vin_or_chassis_normalized": "VIN1"}
        )

    with pytest.raises(ValidationError):
        VehicleCreateRequest.model_validate({"vehicle_code": "VEH-1", "model_year": 1979})

    for forbidden_field in (
        "actor_id",
        "recorded_by",
        "registration_no_normalized",
        "effective_from",
        "effective_to",
        "is_current",
        "recorded_at",
    ):
        with pytest.raises(ValidationError):
            VehicleRegistrationCreateRequest.model_validate(
                {
                    "registration_no": "KA01AB1234",
                    "reason": "Initial plate",
                    forbidden_field: "spoofed",
                }
            )

    with pytest.raises(ValidationError):
        VehicleRegistrationCreateRequest.model_validate(
            {"registration_no": "KA01AB1234", "reason": "   "}
        )

    with pytest.raises(ValidationError):
        VendorCreateRequest.model_validate(
            {"vendor_code": "V-1", "name": "Acme", "status": "PENDING"}
        )

    with pytest.raises(ValidationError):
        VendorUpdateRequest.model_validate({"vendor_code": "V-2", "reason": "Change code"})

    with pytest.raises(ValidationError):
        VendorUpdateRequest.model_validate({"reason": "No fields"})

    with pytest.raises(ValidationError):
        PartCreateRequest.model_validate(
            {
                "part_sku": "SKU-1",
                "name": "Pad",
                "part_category": "BRAKE",
                "vendor_id": "00000000-0000-0000-0000-000000000001",
            }
        )

    with pytest.raises(ValidationError):
        PartCreateRequest.model_validate(
            {
                "part_sku": "SKU-1",
                "name": "Pad",
                "part_category": "BRAKE",
                "compatible_makes_models": [{"make": "Honda", "model": "Activa", "year": 2022}],
            }
        )

    with pytest.raises(ValidationError):
        PartCreateRequest.model_validate(
            {
                "part_sku": "SKU-1",
                "name": "Pad",
                "part_category": "BRAKE",
                "compatible_makes_models": [{"make": "   ", "model": "Activa"}],
            }
        )

    with pytest.raises(ValidationError):
        PartUpdateRequest.model_validate({"part_sku": "SKU-2", "reason": "Change SKU"})

    with pytest.raises(ValidationError):
        PartUpdateRequest.model_validate({"part_category": "ENGINE", "reason": "Change cat"})
