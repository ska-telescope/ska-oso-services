"""
Model specific for the pht
"""

from pydantic import ConfigDict
from ska_ost_osd.osd.views import pht as osd_pht

from ska_oso_services.common.model import AppModel


class PanelCreateResponse(AppModel):
    panel_id: str
    name: str
    proposal_count: int


class PanelCreate(AppModel):
    name: str
    reviewers: list
    proposals: list


class Mid(AppModel):
    """Mid's basic capabilities, and the capabilities a cycle offers, under the policy's name."""

    model_config = ConfigDict(extra="allow")

    basic_capabilities: osd_pht.BasicCapabilitiesMid
    __pydantic_extra__: dict[str, osd_pht.AA2_MID]


class Low(AppModel):
    """Low's basic capabilities, and the capabilities a cycle offers, under the policy's name."""

    model_config = ConfigDict(extra="allow")

    basic_capabilities: osd_pht.BasicCapabilitiesLow
    __pydantic_extra__: dict[str, osd_pht.AA2_LOW]


class Capabilities(AppModel):
    """The telescopes a cycle offers; None for one it does not."""

    mid: Mid | None = None
    low: Low | None = None


class OsdDataModel(AppModel):
    """The OSD data the PHT UI reads for one cycle: the cycle and what it offers."""

    observatory_policy: osd_pht.ObservatoryPolicy
    capabilities: Capabilities
