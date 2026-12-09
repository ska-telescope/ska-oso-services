"""
This module calls the OSD and converts the relevant parts into the
configuration needed for the application.
"""

from enum import Enum
from functools import cache
from importlib.metadata import version
from typing import Union

from pydantic import AliasChoices, BaseModel, Field, dataclasses
from ska_oso_pdm import SubArrayLOW, SubArrayMID, TelescopeType, ValidationArrayAssembly
from ska_oso_pdm._shared.spfrx import (
    NoiseDiodeMode,
    PeriodicNoiseDiodeConfig,
    PseudoRandomNoiseDiodeConfig,
    SPFRxNoiseDiodeDurationUnits,
    TargetSPFRxConfiguration,
)
from ska_oso_pdm.sb_definition.csp.midcbf import Band5bSubband as pdm_Band5bSubband
from ska_oso_pdm.sb_definition.csp.midcbf import CSPSPFRxConfiguration, ReceiverBand
from ska_ost_osd.osd.common.constant import VERSION_FILE_PATH
from ska_ost_osd.osd.common.error_handling import OSDModelError
from ska_ost_osd.osd.models.models import OSDQueryParams
from ska_ost_osd.osd.osd import check_cycle_id, get_available_cycles, get_osd_using_tmdata
from ska_telmodel_client import TMData

from ska_oso_services.common.error_handling import OSDError
from ska_oso_services.common.model import AppModel
from ska_oso_services.validation.model import ValidationIssue

SUPPORTED_COMMON_ARRAY_ASSEMBLIES = ["AA0.5", "AA1", "AA2"]
MID_ARRAY_ASSEMBLIES = ["Mid_ITF"]
LOW_ITF_ARRAY_ASSEMBLY = "Low_ITF"
LOW_ARRAY_ASSEMBLIES = ["AA2_SV", LOW_ITF_ARRAY_ASSEMBLY]

# tmdata's default noise diode mode is a tri-state string ("periodic",
# "pseudo_random", "off"), but PDM's NoiseDiodeMode enum only covers the first
# two - PDM already models "no noise diode" as `noise_diode=None` rather than
# a third mode - so "off" is handled separately below.
NOISE_DIODE_MODE_OFF = "off"

OSD_VERSION = version("ska-ost-osd")
OSD_SOURCE = "car"
# The mapping of cycles to OSD versions is read from the OSD main branch, so that
# cycles published after the pinned ska-ost-osd release are still available.
OSD_CYCLE_MAPPING_VERSION = "main"


@dataclasses.dataclass
class Band5bSubband:
    sub_band: int
    max_frequency_hz: float
    min_frequency_hz: float
    lo_frequency_hz: float
    sideband: str


@dataclasses.dataclass
class FrequencyBand:
    max_frequency_hz: float
    min_frequency_hz: float


@dataclasses.dataclass
class MidFrequencyBand(FrequencyBand):
    rx_id: str
    band5b_subbands: list[Band5bSubband] | None = None


@dataclasses.dataclass
class LowFrequencyBand(FrequencyBand):
    min_coarse_channel: int
    max_coarse_channel: int
    coarse_channel_width_hz: float
    number_continuum_channels_per_coarse_channel: int
    number_zoom_channels_per_coarse_channel: int
    number_pst_channels_per_coarse_channel: int
    number_pss_channels_per_coarse_channel: int


class Subarray(BaseModel):
    name: str
    receptors: list[str | int] = Field(
        validation_alias=AliasChoices("number_dish_ids", "number_station_ids")
    )
    available_bandwidth_hz: float
    number_pst_beams: int
    number_fsps: int


class MidSubarray(Subarray):
    allowed_channel_width_values_hz: list[int]


class LowSubarray(Subarray):
    number_substations: int
    number_subarray_beams: int


class Receptor(BaseModel):
    id: str | int
    label: str


# A capability holds the same data as its subarray, except that the receptors
# are given with their labels rather than as a list of ids
class MidCapability(MidSubarray):
    receptors: list[Receptor]


class LowCapability(LowSubarray):
    receptors: list[Receptor]


class Constraints(BaseModel):
    sun_avoidance_angle_deg: float
    moon_avoidance_angle_deg: float
    jupiter_avoidance_angle_deg: float
    min_elevation_deg: float
    max_elevation_deg: float


class PeriodicNoiseDiode(BaseModel):
    mode: str = NoiseDiodeMode.PERIODIC
    period_ms: float
    duty_cycle_ms: float
    phase_shift_ms: float


class PseudoRandomNoiseDiode(BaseModel):
    mode: str = NoiseDiodeMode.PSEUDO_RANDOM
    binary_polynomial: int
    seed: int
    dwell_ms: float


class TargetSPFRx(TargetSPFRxConfiguration):
    noise_diode_options: list[PeriodicNoiseDiode | PseudoRandomNoiseDiode]
    default_noise_diode_mode: str


class SyncPPS(Enum):
    UNSET = "unset"
    ON = "on"
    OFF = "off"


class CSPSPFRx(BaseModel):
    sync_pps: SyncPPS
    saturation_threshold: float


class SPFRxParameters(BaseModel):
    target_spfrx: TargetSPFRx
    csp_spfrx: CSPSPFRx


@dataclasses.dataclass
class LowCBFMetrics:
    processors_ready_percent: float


@dataclasses.dataclass
class LowQualityAttributeMetrics:
    cbf: LowCBFMetrics


class MidConfiguration(AppModel):
    frequency_band: list[MidFrequencyBand]
    constraints: Constraints
    subarrays: list[Subarray]
    # Populated per request from the subarrays - see odt.api.configuration
    capabilities: list[MidCapability] = []
    spfrx_defaults: SPFRxParameters


class LowConfiguration(AppModel):
    frequency_band: LowFrequencyBand
    constraints: Constraints
    quality_attribute_metrics: LowQualityAttributeMetrics
    subarrays: list[LowSubarray]
    # Populated per request from the subarrays - see odt.api.configuration
    capabilities: list[LowCapability] = []


class Configuration(AppModel):
    ska_mid: MidConfiguration
    ska_low: LowConfiguration
    # Problems found in the configuration data that do not prevent it being returned
    issues: list[ValidationIssue] = []


@cache
def configuration_from_osd() -> Configuration:
    """
    Calls the OSD and converts the response into a Configuration
    with information for the UI.

    Note: currently this method uses the OSD as a library rather than
     a service, calling its lower level functions directly.
    """
    tmdata = get_osd_tmdata()
    return Configuration(
        ska_mid=_get_mid_telescope_configuration(tmdata=tmdata),
        ska_low=_get_low_telescope_configuration(tmdata=tmdata),
    )


def _get_mid_telescope_configuration(tmdata: TMData) -> MidConfiguration:

    mid_response = get_osd_data(capabilities="mid", source=OSD_SOURCE, osd_version=OSD_VERSION)[
        "capabilities"
    ]["mid"]

    subarrays = [
        MidSubarray(
            name=array_assembly,
            **mid_response[array_assembly],
        )
        for array_assembly in SUPPORTED_COMMON_ARRAY_ASSEMBLIES + MID_ARRAY_ASSEMBLIES
    ]

    receiver_information = mid_response["basic_capabilities"]["receiver_information"]

    def frequency_band_from_receiver_information_for_band(receiver_information):
        band5b_subbands = (
            [Band5bSubband(**sub_band) for sub_band in receiver_information["sub_bands"]]
            if receiver_information["rx_id"] == "Band_5b"
            else None
        )

        return MidFrequencyBand(**receiver_information, band5b_subbands=band5b_subbands)

    return MidConfiguration(
        frequency_band=[
            frequency_band_from_receiver_information_for_band(receiver_info)
            for receiver_info in receiver_information
        ],
        constraints=_get_telescope_constraints(telescope=TelescopeType.SKA_MID, tmdata=tmdata),
        subarrays=subarrays,
        spfrx_defaults=_get_spfrx_defaults(tmdata=tmdata),
    )


def _get_low_telescope_configuration(tmdata: TMData) -> LowConfiguration:

    low_response = get_osd_data(capabilities="low", source=OSD_SOURCE, osd_version=OSD_VERSION)[
        "capabilities"
    ]["low"]

    subarrays = [
        LowSubarray(
            name=array_assembly,
            **low_response[array_assembly],
        )
        for array_assembly in SUPPORTED_COMMON_ARRAY_ASSEMBLIES + LOW_ARRAY_ASSEMBLIES
    ]

    quality_attribute_metrics = low_response["quality_attribute_metrics"]
    receiver_information = low_response["basic_capabilities"]

    return LowConfiguration(
        frequency_band=LowFrequencyBand(**receiver_information),
        constraints=_get_telescope_constraints(telescope=TelescopeType.SKA_LOW, tmdata=tmdata),
        quality_attribute_metrics=LowQualityAttributeMetrics(**quality_attribute_metrics),
        subarrays=subarrays,
    )


def _get_telescope_constraints(telescope: TelescopeType, tmdata: TMData) -> Constraints:
    if telescope == TelescopeType.SKA_MID:
        path_prefix = "ska1_mid/mid_"
    else:
        path_prefix = "ska1_low/low_"

    default_constraints_dict = tmdata[f"{path_prefix}defaults.json"].get_dict()["constraints"]
    capabilities_constraints_dict = tmdata[f"{path_prefix}capabilities.json"].get_dict()[
        "constraints"
    ]

    constraints = Constraints(**{**capabilities_constraints_dict, **default_constraints_dict})

    return constraints


def _get_spfrx_defaults(tmdata: TMData) -> SPFRxParameters:
    defaults = tmdata["ska1_mid/mid_defaults.json"].get_dict()["defaults"]

    dish_spfrx_params = defaults["target"]["dish_spfrx_params"]
    noise_diode = dish_spfrx_params["noise_diode"]

    noise_diode_options = [
        PeriodicNoiseDiode(**noise_diode["periodic"]),
        PseudoRandomNoiseDiode(**noise_diode["pseudo_random"]),
    ]

    default_mode = noise_diode["mode"]

    target_spfrx_params = {
        key: value for key, value in dish_spfrx_params.items() if key != "noise_diode"
    }

    return SPFRxParameters(
        target_spfrx=TargetSPFRx(
            **target_spfrx_params,
            noise_diode_options=noise_diode_options,
            default_noise_diode_mode=default_mode,
        ),
        csp_spfrx=CSPSPFRx(**defaults["csp_configuration"]["spfrx"]),
    )


@cache
def get_osd_cycles():
    """
    Wrapper function for `get_available_cycles` that fetches osd data

    This function calls `get_available_cycles`, and returns the sorted cycle
    numbers. If it raises an `OSDModelError` or `ValueError`, this function
    wraps and raises it as an `OSDError`
    """
    try:
        cycle_numbers = get_available_cycles(get_osd_tmdata(OSD_CYCLE_MAPPING_VERSION))
    except (OSDModelError, ValueError) as error:
        raise OSDError(error) from error
    return {"cycles": sorted(cycle_numbers)}


@cache
def get_osd_tmdata(osd_version: str = OSD_VERSION):
    """
    Wrapper function to fetch tmdata from the OSD that is not integrated into the
    OSD source code
    """
    tmdata = TMData([f"car:ost/ska-ost-osd?{osd_version}"], update=True)
    return tmdata


@cache
def _get_osd_version_for_cycle(cycle_id: int) -> str:
    """
    Resolve a PPT cycle number to the ska-ost-osd/CAR release version whose
    tmdata contains that cycle's OSD data.

    The mapping is read from the same OSD version as `get_osd_cycles`, so that
    every cycle it lists can be resolved here.
    """
    tmdata = get_osd_tmdata(OSD_CYCLE_MAPPING_VERSION)
    versions_dict = tmdata[VERSION_FILE_PATH].get_dict()
    osd_version, cycle_errors = check_cycle_id(
        tmdata=tmdata, cycle_id=cycle_id, versions_dict=versions_dict
    )
    if cycle_errors:
        raise ValueError(cycle_errors)
    return osd_version


@cache
def get_osd_data(*args, **kwargs):
    """
    Wrapper function for `get_osd_using_tmdata` that fetches osd data

    This function constructs an `OSDQueryParams` object from the given
    arguments and keyword arguments, calls `get_osd_using_tmdata` with these
    parameters, and returns the result data. If it raises an `OSDModelError`
    or `ValueError`, this function wraps and raises it as an `OSDError`
    """
    try:
        params = OSDQueryParams(*args, **kwargs)
        tmdata = (
            get_osd_tmdata(_get_osd_version_for_cycle(params.cycle_id))
            if params.cycle_id is not None
            else get_osd_tmdata()
        )
        osd_data = get_osd_using_tmdata(
            tm_data=tmdata,
            capabilities=params.capabilities,
            array_assembly=params.array_assembly,
            cycle_id=params.cycle_id,
            process_templates=True,
        )
    except (OSDModelError, ValueError) as error:
        raise OSDError(error)
    return osd_data


def get_telescope_observing_constraint(telescope: TelescopeType, parameter: str):
    """
    Utility function to extract an observing constraint from the OSD
    """
    osd = configuration_from_osd()
    if telescope == TelescopeType.SKA_MID:
        constraints = osd.ska_mid.constraints
    else:
        constraints = osd.ska_low.constraints

    if parameter not in type(constraints).model_fields:
        raise ValueError(f"{parameter} is not a valid observing constraint for {telescope.value}")

    return getattr(constraints, parameter)


def get_low_basic_capability_parameter_from_osd(parameter: str):
    """
    Utility function to extract one of the SKA Low basic capabilities from the OSD
    """
    osd = configuration_from_osd()

    telescope_osd = osd.ska_low.frequency_band
    if not hasattr(telescope_osd, parameter):
        raise ValueError(f"{parameter} is not available for validation for SKA Low")

    return getattr(telescope_osd, parameter)


def get_mid_frequency_band_data_from_osd(
    obs_band: ReceiverBand, band5b_subband: Union[pdm_Band5bSubband, None] = None
) -> Union[MidFrequencyBand, Band5bSubband]:
    """
    Utility function to extract SKA Mid frequency band data from the OSD
    """
    if obs_band != ReceiverBand.BAND_5B and band5b_subband is not None:
        raise ValueError(f"Cannot specify and band 5b subband for band {obs_band}")
    elif obs_band == ReceiverBand.BAND_5B and band5b_subband is None:
        raise ValueError("Band 5b subband must be specified for band 5b observation")

    osd = configuration_from_osd()
    bands = osd.ska_mid.frequency_band

    if band5b_subband is None:
        band_info = next(band for band in bands if band.rx_id == "Band_" + obs_band.value)

    else:
        subbands_info = next(
            band for band in bands if band.rx_id == "Band_" + obs_band.value
        ).band5b_subbands
        band_info = next(
            subband for subband in subbands_info if subband.sub_band == band5b_subband.value
        )

    return band_info


def get_subarray_specific_parameter_from_osd(
    telescope: TelescopeType,
    validation_array_assembly: Union[ValidationArrayAssembly, SubArrayMID, SubArrayLOW],
    parameter: str,
):
    """
    utility function to extract subarray specific parameters from the OSD
    """
    osd = configuration_from_osd()

    if not hasattr(osd, telescope.value):
        raise ValueError(f"Invalid telescope: {telescope.value}")

    telescope_osd = getattr(osd, telescope.value)

    # extracting the subarray from the OSD
    subarray = next(
        (
            subarray
            for subarray in telescope_osd.subarrays
            if subarray.name == validation_array_assembly.value
        ),
        None,
    )

    if not subarray:
        raise ValueError(
            f"Invalid validation array assembly {validation_array_assembly} for {telescope.value}"
        )

    if parameter not in type(subarray).model_fields:
        raise ValueError(
            f"{parameter} is not available for validation for "
            f"{telescope.value} array assembly {validation_array_assembly.value}"
        )

    return getattr(subarray, parameter)


def get_default_pdm_target_spfrx() -> TargetSPFRxConfiguration:
    target_spfrx = configuration_from_osd().ska_mid.spfrx_defaults.target_spfrx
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
    csp_spfrx = configuration_from_osd().ska_mid.spfrx_defaults.csp_spfrx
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
