"""
This module calls the OSD and converts the relevant parts into the
configuration needed for the application.
"""

from functools import cache
from typing import Literal

from pydantic import BaseModel
from ska_oso_pdm import TelescopeType
from ska_oso_pdm._shared.spfrx import (
    NoiseDiodeMode,
    PeriodicNoiseDiodeConfig,
    PseudoRandomNoiseDiodeConfig,
    SPFRxNoiseDiodeDurationUnits,
    TargetSPFRxConfiguration,
)
from ska_oso_pdm.sb_definition.csp.midcbf import CSPSPFRxConfiguration
from ska_ost_osd.osd.adapters.tmdata import TMDataRepository
from ska_ost_osd.osd.common.constant import Telescope
from ska_ost_osd.osd.models.capabilities import LowCapabilities, MidCapabilities
from ska_ost_osd.osd.models.defaults import SyncPPS
from ska_ost_osd.osd.views import odt
from ska_telmodel_client import TMData

from ska_oso_services.common.model import AppModel
from ska_oso_services.settings import get_settings
from ska_oso_services.validation.model import ValidationIssue

# The OSD array assembly of each telescope that holds every ITF receptor of that
# telescope. This is hopefully temporary until the OSD has a telescope for each ITF.
ITF_ARRAY_ASSEMBLIES = {Telescope.SKA_MID: "Mid_ITF", Telescope.SKA_LOW: "Low_ITF"}

# The SKA Mid ITF has no telmodel data at present, so we set its name here
MID_ITF_NAME = "SKA-Mid-ITF"

# tmdata's default noise diode mode is a tri-state string ("periodic",
# "pseudo_random", "off"), but PDM's NoiseDiodeMode enum only covers the first
# two - PDM already models "no noise diode" as `noise_diode=None` rather than
# a third mode - so "off" is handled separately below.
NOISE_DIODE_MODE_OFF = "off"

# (array assembly, policy) for each subarray the ODT serves, in the order it
# lists them. A subarray is named after its policy, or else its array assembly.
MID_SUBARRAYS: list[tuple[str, str | None]] = [
    ("AA0.5", None),
    ("AA1", None),
    ("AA2", None),
]
LOW_SUBARRAYS: list[tuple[str, str | None]] = [
    ("AA0.5", None),
    ("AA1", None),
    ("AA2", None),
    ("AA2", "AA2_SV"),
]
SUBARRAYS = {Telescope.SKA_MID: MID_SUBARRAYS, Telescope.SKA_LOW: LOW_SUBARRAYS}

TELESCOPE_NAMES = {TelescopeType.SKA_MID: "SKA Mid", TelescopeType.SKA_LOW: "SKA Low"}


class Receptor(BaseModel):
    id: str | int
    label: str


# The receptors of a subarray are the OSD receptor ids. Its expanded_receptors
# give a consistent id and label for each receptor:
# * For the SKA Mid receptors their ids, are the same as their labels.
# * The SKA Low receptors are labelled from the SKA Low layout,
# * and the SKA Low ITF receptors from their ITF's TMData, with any ITF station
#   missing from the OSD receptors added
# see odt.api.configuration.


class MidSubarray(odt.MidSubarray):
    expanded_receptors: list[Receptor]


class LowSubarray(odt.LowSubarray):
    expanded_receptors: list[Receptor]


class MidTelescopeConfiguration(AppModel):
    telescope_type: Literal[TelescopeType.SKA_MID] = TelescopeType.SKA_MID
    name: str
    frequency_band: list[odt.MidFrequencyBand]
    constraints: odt.Constraints
    subarrays: list[MidSubarray]
    spfrx_defaults: odt.SPFRxParameters


class LowTelescopeConfiguration(AppModel):
    telescope_type: Literal[TelescopeType.SKA_LOW] = TelescopeType.SKA_LOW
    name: str
    frequency_band: odt.LowFrequencyBand
    constraints: odt.Constraints
    quality_attribute_metrics: odt.LowQualityAttributeMetrics
    subarrays: list[LowSubarray]


class Configuration(AppModel):
    """
    The ODT configuration of each telescope. The telescope_type of each says
    which of the two configurations it has, and is the PDM TelescopeType to use
    for it, e.g. ska_low for an SKA Low ITF.

    The SKA Low ITF telescopes are read from their TMData, so are None if it
    cannot be retrieved, or has no environment for the telescope.
    """

    ska_mid: MidTelescopeConfiguration
    ska_mid_itf: MidTelescopeConfiguration
    ska_low: LowTelescopeConfiguration
    ska_low_itf_ci: LowTelescopeConfiguration | None = None
    ska_low_itf_em: LowTelescopeConfiguration | None = None
    # Problems found in the configuration data that do not prevent it being returned
    issues: list[ValidationIssue] = []


# The ids of the SKA Low ITF telescopes that the Configuration has a field for
LOW_ITF_TELESCOPE_IDS = [
    name for name in Configuration.model_fields if name.startswith("ska_low_itf_")
]


@cache
def osd_repository() -> TMDataRepository:
    """
    The OSD repository, reading the OSD's tmdata from the sources in OSD_TMDATA,
    which the Helm chart sets from global.oso.osd_tmdata, by default OSD main in
    the CAR. It is read once per process, so a change to OSD_TMDATA, or to the
    data published for OSD main, needs a restart.
    """
    return TMDataRepository(TMData(get_settings().osd_tmdata, update=True))


def array_assembly_and_policy(telescope: Telescope, name: str) -> tuple[str, str | None]:
    """
    The OSD array assembly and policy of the subarray with a name, e.g. "AA2_SV"
    is the AA2 array assembly with the AA2_SV policy applied. A name that isn't
    one of the subarrays is taken as an array assembly with no policy.
    """
    for array_assembly, policy in SUBARRAYS[telescope]:
        if (policy or array_assembly) == name:
            return array_assembly, policy
    return name, None


def get_capabilities(telescope: Telescope, name: str) -> MidCapabilities | LowCapabilities:
    """
    The capabilities of the subarray with a name, e.g. a PDM
    ValidationArrayAssembly or SubArrayLOW value.

    :raises ArrayAssemblyNotFoundError: if the OSD has no such array assembly
    """
    return osd_repository().get_capabilities(
        telescope, *array_assembly_and_policy(telescope, name)
    )


def labelled_subarray(
    subarray: odt.MidSubarray | odt.LowSubarray,
    receptor_ids: list[str | int] | None = None,
    labels: dict[str | int, str] | None = None,
) -> MidSubarray | LowSubarray:
    """
    Converts an OSD subarray, keeping its OSD receptor ids and giving each of
    its expanded receptors alongside its label.

    :param receptor_ids: The expanded receptor ids, if not the OSD receptors.
    :param labels: The receptor labels. A receptor without one is labelled by its id.
    """
    labels = labels or {}
    receptor_ids = subarray.receptors if receptor_ids is None else receptor_ids
    subarray_type = MidSubarray if isinstance(subarray, odt.MidSubarray) else LowSubarray
    return subarray_type(
        **subarray.model_dump(),
        expanded_receptors=[
            Receptor(id=receptor_id, label=labels.get(receptor_id, str(receptor_id)))
            for receptor_id in receptor_ids
        ],
    )


def _odt_subarrays(telescope: Telescope) -> list[odt.MidSubarray] | list[odt.LowSubarray]:
    return [
        odt.get_subarray(osd_repository(), telescope, array_assembly, policy)
        for array_assembly, policy in SUBARRAYS[telescope]
    ]


def _mid_telescope_configuration(
    telescope: Telescope, name: str, subarrays: list[odt.MidSubarray]
) -> MidTelescopeConfiguration:
    repository = osd_repository()
    return MidTelescopeConfiguration(
        name=name,
        frequency_band=odt.get_frequency_band(repository, telescope),
        constraints=odt.get_constraints(repository, telescope),
        subarrays=[labelled_subarray(subarray) for subarray in subarrays],
        spfrx_defaults=odt.get_spfrx_defaults(repository),
    )


def _low_telescope_configuration(
    telescope: Telescope, name: str, subarrays: list[odt.LowSubarray]
) -> LowTelescopeConfiguration:
    repository = osd_repository()
    return LowTelescopeConfiguration(
        name=name,
        frequency_band=odt.get_frequency_band(repository, telescope),
        constraints=odt.get_constraints(repository, telescope),
        quality_attribute_metrics=odt.get_quality_attribute_metrics(repository),
        subarrays=[labelled_subarray(subarray) for subarray in subarrays],
    )


@cache
def configuration_from_osd() -> Configuration:
    """
    Builds the Configuration of the SKA Mid, SKA Mid ITF and SKA Low telescopes
    for the ODT UI from the OSD's ODT view. The SKA Low ITF telescopes are added
    per request from their TMData - see odt.api.configuration.
    """
    mid_itf_id = itf_telescope_id(MID_ITF_NAME)
    return Configuration(
        ska_mid=_mid_telescope_configuration(
            Telescope.SKA_MID,
            TELESCOPE_NAMES[TelescopeType.SKA_MID],
            _odt_subarrays(Telescope.SKA_MID),
        ),
        ska_mid_itf=itf_configuration_from_osd(Telescope.SKA_MID, mid_itf_id, MID_ITF_NAME),
        ska_low=_low_telescope_configuration(
            Telescope.SKA_LOW,
            TELESCOPE_NAMES[TelescopeType.SKA_LOW],
            _odt_subarrays(Telescope.SKA_LOW),
        ),
    )


def itf_telescope_id(name: str) -> str:
    """The telescope id of an ITF name, e.g. SKA-Low-ITF-CI is ska_low_itf_ci."""
    return name.lower().replace("-", "_")


@cache
def itf_osd_subarrays(
    base_telescope: Telescope, telescope_id: str
) -> tuple[list[odt.MidSubarray] | list[odt.LowSubarray], bool]:
    """
    The OSD subarrays of an ITF telescope, with the OSD receptor ids.

    Once the OSD has a telescope with the ITF's id, its array assemblies are
    its subarrays. Until then the ITF telescope has the one ITF subarray of its
    base telescope (Mid_ITF or Low_ITF), which is shared by every ITF of it.

    :param base_telescope: The telescope the ITF is a test facility for.
    :return: The subarrays, and whether they are the shared ITF subarray.
    """
    telescope = _osd_telescope(telescope_id)
    if telescope is None:
        return [
            odt.get_subarray(
                osd_repository(), base_telescope, ITF_ARRAY_ASSEMBLIES[base_telescope]
            )
        ], True
    return [
        odt.get_subarray(osd_repository(), telescope, capabilities.array_assembly)
        for capabilities in osd_repository().get_array_assembly_capabilities(telescope)
    ], False


@cache
def itf_configuration_from_osd(
    base_telescope: Telescope, telescope_id: str, name: str
) -> MidTelescopeConfiguration | LowTelescopeConfiguration:
    """
    The configuration of an ITF telescope from the OSD, read from the OSD's
    telescope with the ITF's id once it has one, or else from its base telescope.
    """
    telescope = _osd_telescope(telescope_id) or base_telescope
    subarrays, _ = itf_osd_subarrays(base_telescope, telescope_id)
    if base_telescope == Telescope.SKA_MID:
        return _mid_telescope_configuration(telescope, name, subarrays)
    return _low_telescope_configuration(telescope, name, subarrays)


def _osd_telescope(telescope_id: str) -> Telescope | None:
    """The OSD telescope with an id, or None if the OSD does not have one."""
    try:
        return Telescope(telescope_id)
    except ValueError:
        return None


def get_default_pdm_target_spfrx() -> TargetSPFRxConfiguration:
    target_spfrx = osd_repository().get_defaults(Telescope.SKA_MID).spfrx_defaults.target_spfrx
    default_mode = target_spfrx.default_noise_diode_mode

    valid_modes = [NOISE_DIODE_MODE_OFF, *(m.value for m in NoiseDiodeMode)]
    if default_mode not in valid_modes:
        raise ValueError(
            f"default noise diode mode {default_mode} is not supported, "
            f"options are {', '.join(valid_modes)}, please update the tmdata "
            "file accordingly"
        )

    options_by_mode = {option.mode.value: option for option in target_spfrx.noise_diode_options}
    diode = None if default_mode == NOISE_DIODE_MODE_OFF else options_by_mode[default_mode]

    data = target_spfrx.model_dump(exclude={"noise_diode_options", "default_noise_diode_mode"})
    data["noise_diode"] = _noise_diode_osd_to_pdm(diode)

    return TargetSPFRxConfiguration(**data)


def _noise_diode_osd_to_pdm(diode):
    """
    Private function that maps the non quantity OSD noise diode option to a PDM
    noise diode config model, converting `*_ms` fields to the {"value", "unit"}
    dicts that PDM's Quantity fields validate directly.
    """
    if diode is None:
        return None

    converted = {}
    for field, value in diode.model_dump().items():
        if field.endswith("_ms"):
            converted[field.removesuffix("_ms")] = {
                "value": value,
                "unit": SPFRxNoiseDiodeDurationUnits.MILLISECONDS,
            }
        else:
            converted[field] = value

    if diode.mode == NoiseDiodeMode.PERIODIC:
        return PeriodicNoiseDiodeConfig(**converted)
    if diode.mode == NoiseDiodeMode.PSEUDO_RANDOM:
        return PseudoRandomNoiseDiodeConfig(**converted)
    raise ValueError(f"no config mapping for noise diode mode {diode.mode!r}")


def get_defaults_pdm_csp_spfrx() -> CSPSPFRxConfiguration:
    csp_spfrx = osd_repository().get_defaults(Telescope.SKA_MID).spfrx_defaults.csp_spfrx
    return CSPSPFRxConfiguration(
        sync_pps=_sync_pps_osd_to_pdm(csp_spfrx.sync_pps),
        saturation_threshold=csp_spfrx.saturation_threshold,
    )


def _sync_pps_osd_to_pdm(sync_pps: SyncPPS) -> bool | None:
    """
    Private function that maps the OSD's tri-state sync_pps value to the
    bool/None of PDM's CSPSPFRxConfiguration.sync_pps.
    """
    return {SyncPPS.ON: True, SyncPPS.OFF: False, SyncPPS.UNSET: None}[sync_pps]
