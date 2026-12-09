import logging

from fastapi import APIRouter
from ska_aaa_authhelpers import Role
from ska_ost_osd.osd.views.odt import LowSubarray, Subarray

from ska_oso_services.common.auth import Permissions, Scope
from ska_oso_services.common.itfmapper import SubarrayDetail, get_itf_subarrays
from ska_oso_services.common.osdmapper import (
    LOW_ITF_ARRAY_ASSEMBLY,
    Configuration,
    LowCapability,
    MidCapability,
    Receptor,
    configuration_from_osd,
)
from ska_oso_services.validation.model import ValidationIssue, ValidationIssueType

LOGGER = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "/configuration",
    summary="Get static configuration data used by the ODT UI that is sourced from the OSD "
    "and the SKA Low ITF telescope model data.",
    dependencies=[Permissions(roles={Role.ANY}, scopes=Scope)],
)
def configuration_get() -> Configuration:
    LOGGER.debug("GET /configuration")
    configuration = configuration_from_osd()
    # The OSD configuration is cached, whereas the ITF subarray details can be
    # reloaded, so they are applied to the Low_ITF subarray on each request.
    itf_subarrays = get_itf_subarrays()
    issues = _stations_not_in_receptors(configuration, itf_subarrays)
    if issues:
        # The ITF data may have been corrected since it was loaded, so check
        # again (at most once per retry interval) before reporting the issues
        itf_subarrays = get_itf_subarrays(refresh=True)
        issues = _stations_not_in_receptors(configuration, itf_subarrays)

    itf_stations = [station for detail in itf_subarrays for station in detail.allowed_stations]
    itf_labels = {station.id: station.label for station in itf_stations}
    low_subarrays = [
        (
            _with_itf_stations_in_receptors(subarray, [station.id for station in itf_stations])
            if subarray.name == LOW_ITF_ARRAY_ASSEMBLY
            else subarray
        )
        for subarray in configuration.ska_low.subarrays
    ]

    return configuration.model_copy(
        update={
            "ska_mid": configuration.ska_mid.model_copy(
                update={
                    "capabilities": [
                        _as_capability(subarray, MidCapability)
                        for subarray in configuration.ska_mid.subarrays
                    ]
                }
            ),
            "ska_low": configuration.ska_low.model_copy(
                update={
                    "subarrays": low_subarrays,
                    "capabilities": [
                        _as_capability(
                            subarray,
                            LowCapability,
                            itf_labels if subarray.name == LOW_ITF_ARRAY_ASSEMBLY else {},
                        )
                        for subarray in low_subarrays
                    ],
                }
            ),
            "issues": configuration.issues + issues,
        }
    )


def _as_capability(
    subarray: Subarray,
    capability_type: type[MidCapability] | type[LowCapability],
    labels: dict[str | int, str] | None = None,
) -> MidCapability | LowCapability:
    """
    Duplicates the subarray with each receptor id given alongside its label.
    Only the ITF stations have labels, so any other receptor is labelled by its id.
    """
    labels = labels or {}
    return capability_type(
        **subarray.model_dump(exclude={"receptors"}),
        receptors=[
            Receptor(id=receptor, label=labels.get(receptor, str(receptor)))
            for receptor in subarray.receptors
        ],
    )


def _with_itf_stations_in_receptors(subarray: LowSubarray, station_ids: list[int]) -> LowSubarray:
    """
    Adds any ITF station ids that are missing from the OSD receptors, so that a
    mismatch between the two sources does not prevent the stations being used.
    """
    receptors = list(subarray.receptors)
    receptors.extend(station_id for station_id in station_ids if station_id not in receptors)
    return subarray.model_copy(update={"receptors": receptors})


def _stations_not_in_receptors(
    configuration: Configuration, itf_subarrays: list[SubarrayDetail]
) -> list[ValidationIssue]:
    """
    Checks the ITF stations against the OSD receptors of the Low_ITF subarray,
    before any ITF stations are added to them.
    """
    issues = []
    for index, subarray in enumerate(configuration.ska_low.subarrays):
        if subarray.name != LOW_ITF_ARRAY_ASSEMBLY:
            continue
        receptors = set(subarray.receptors)
        for detail in itf_subarrays:
            unknown_ids = [
                station.id for station in detail.allowed_stations if station.id not in receptors
            ]
            if unknown_ids:
                issues.append(
                    _station_issue(
                        subarray, detail, unknown_ids, f"$.ska_low.subarrays[{index}].receptors"
                    )
                )
    return issues


def _station_issue(
    subarray: LowSubarray, detail: SubarrayDetail, unknown_ids: list[int], field: str
) -> ValidationIssue:
    return ValidationIssue(
        message=f"The allowed stations {unknown_ids} of the '{detail.name}' subarray are "
        f"not in the OSD receptors of the '{subarray.name}' subarray. They have been added "
        "to its receptors, but may fail validation against it.",
        field=field,
        level=ValidationIssueType.WARNING,
    )
