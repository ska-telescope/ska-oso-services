from typing import Annotated, Tuple

from pydantic import Field, HttpUrl, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEFAULT_AUDIENCES = (
    # We default to "live" because in the case of a misconfiguration
    # we want to fail-safe to the most-restrictive setting.
    # Put another way: if someone goofs up, it's better if a dev
    # environment is accidentally accepting prod tokens than
    # vice versa
    "live:pht",
    "live:odt",
    # TODO: Remove this MS Entra once all clients are fully migrated to Indigo.
    "api://e4d6bb9b-cdd0-46c4-b30a-d045091b501b",
)

# A group path below another: one or more "/"-separated, non-empty names
SUBGROUP_PATTERN = r"^(/[^/\s]+)+$"

# SIMBAD is hosted by CDS, with mirrors at Harvard and IDIA that are tried in turn
# if CDS is unavailable
DEFAULT_SIMBAD_SERVERS = ("simbad.cds.unistra.fr", "simbad.harvard.edu", "simbad.idia.ac.za")

# The OSD's tmdata on its main branch, as published to the CAR
DEFAULT_OSD_TMDATA = ("car:ost/ska-ost-osd?main#tmdata",)

# The SKA Low layout, which holds the station labels, as published to the CAR
DEFAULT_LOW_LAYOUT_TMDATA = "car:ska-telmodel-data?main#tmdata"
# The path of the SKA Low layout within its TMData source. This is the
# ska-telmodel-data convention, also passed as array_layout_path to TMC and SDP.
DEFAULT_LOW_LAYOUT_PATH = "instrument/ska1_low/layout/low-layout.json"

# Default expiry for S3 presigned URLs
PRESIGNED_URL_EXPIRY_TIME = 60


class ConfigBase(BaseSettings):
    model_config = SettingsConfigDict(
        frozen=True,
        extra="ignore",
        validate_by_name=True,
        validate_by_alias=True,
    )


def _comma_separated(value: object) -> object:
    """Splits an environment variable's comma-separated values into a tuple."""
    if isinstance(value, str):
        return tuple(part.strip() for part in value.split(",") if part.strip())
    return value


class ODAConfig(ConfigBase):
    """Configuration for the Online Data Archive (ODA)."""

    host: str = Field(default="localhost", alias="PGHOST")
    port: int = Field(default=5432, alias="PGPORT")
    db: str = Field(default="oda", alias="PGDATABASE")
    user: str = Field(default="oda_admin", alias="PGUSER")
    password: str = Field(default="", alias="PGPASSWORD")


class AuthConfig(ConfigBase):
    """Configuration for Authentication and Authorization."""

    audience: Annotated[Tuple[str, ...], NoDecode] = Field(
        default=DEFAULT_AUDIENCES,
        alias="SKA_AUTH_AUDIENCE",
    )
    pipeline_tests_deployment: bool = Field(default=False, alias="PIPELINE_TESTS_DEPLOYMENT")

    @field_validator("audience", mode="before")
    def _parse_audience(cls, value: object) -> object:
        return _comma_separated(value)


class S3Config(ConfigBase):
    """Configuration for S3 Object Storage."""

    access_key: str | None = Field(default=None, alias="AWS_ACCESS_KEY_ID")
    secret_key: str | None = Field(default=None, alias="AWS_SECRET_ACCESS_KEY")
    session_token: str | None = Field(default=None, alias="AWS_SESSION_TOKEN")
    bucket: str = Field(alias="AWS_PHT_BUCKET_NAME")
    region: str = Field(alias="AWS_REGION")
    expiry: int = Field(default=PRESIGNED_URL_EXPIRY_TIME, alias="PRESIGNED_URL_EXPIRY_TIME")


class UserPortalConfig(ConfigBase):
    base_url: HttpUrl = Field(
        alias="USER_PORTAL_BASE_URL",
        description="The base URL for the SKAO User Portal in this environment.",
    )
    timeout: int = Field(
        default=10,
        alias="USER_PORTAL_TIMEOUT",
        description="How long to wait (in seconds) before User Portal requests time out",
    )
    token_url: HttpUrl = Field(
        alias="USER_PORTAL_TOKEN_URL",
        description="OAuth2 token endpoint for the User Portal client-credentials grant",
    )
    client_id: str = Field(
        min_length=1,
        alias="USER_PORTAL_CLIENT_ID",
        description="OAuth2 client ID for the User Portal client-credentials grant",
    )
    client_secret: SecretStr = Field(
        min_length=1,
        alias="USER_PORTAL_CLIENT_SECRET",
        description="OAuth2 client secret for the User Portal client-credentials grant",
    )
    token_scope: str = Field(
        min_length=1,
        alias="USER_PORTAL_TOKEN_SCOPE",
        description="Space-separated scopes to request in the client-credentials grant",
    )
    token_audience: str = Field(
        min_length=1,
        alias="USER_PORTAL_TOKEN_AUDIENCE",
        description="Audience to request in the client-credentials grant, e.g. test:portal",
    )


class GroupNamesConfig(ConfigBase):
    """
    How the access groups of proposals and panels are named. Proposals have three tiers
    (members, Co-Investigators with edit rights, PIs) and panels two (members, chairs).
    Each suffix is appended to the base group's name, and must name a subgroup of it:
    tokens carry every group above the ones a user is in, so a PI or chair can read only
    because their group sits under the members' group. The "/" also keeps a suffix from
    being read as part of a SKUID.
    """

    base: str = Field(
        default="app:pht:{skuid}",
        alias="PHT_GROUP_BASE",
        description="Name of a proposal's or panel's members group, with {skuid} for its ID",
    )
    coi_suffix: str = Field(
        default="/w",
        pattern=SUBGROUP_PATTERN,
        alias="PHT_GROUP_COI_SUFFIX",
        description="Suffix of a proposal's group for Co-Investigators with edit rights",
    )
    pi_suffix: str = Field(
        default="/w/a",
        pattern=SUBGROUP_PATTERN,
        alias="PHT_GROUP_PI_SUFFIX",
        description="Suffix of a proposal's group for its PIs, under the CoI suffix",
    )
    chair_suffix: str = Field(
        default="/w/a",
        pattern=SUBGROUP_PATTERN,
        alias="PHT_GROUP_CHAIR_SUFFIX",
        description="Suffix of a panel's group for its chairs",
    )

    @field_validator("base")
    def _one_skuid_placeholder(cls, value: str) -> str:
        if value.count("{skuid}") != 1:
            raise ValueError("must contain {skuid} exactly once")
        return value

    @model_validator(mode="after")
    def _pis_under_cois(self) -> "GroupNamesConfig":
        # So that a PI's token carries the CoI group, and with it edit rights
        if not self.pi_suffix.startswith(self.coi_suffix + "/"):
            raise ValueError("The PI suffix must be a subgroup of the Co-Investigator suffix")
        return self


class Settings(ConfigBase):
    """Centralized application settings."""

    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    production: bool = Field(default=False, alias="PRODUCTION")
    api_path_prefix: str = Field(default="", alias="API_PATH_PREFIX")
    engineering_api_enabled: bool = Field(default=True, alias="ENGINEERING_API_ENABLED")
    sdp_script_tmdata: str | None = Field(default=None, alias="SDP_SCRIPT_TMDATA")
    low_itf_tmdata: str | None = Field(default=None, alias="LOW_ITF_TMDATA")
    low_layout_tmdata: str | None = Field(
        default=DEFAULT_LOW_LAYOUT_TMDATA, alias="LOW_LAYOUT_TMDATA"
    )
    low_layout_path: str = Field(default=DEFAULT_LOW_LAYOUT_PATH, alias="LOW_LAYOUT_PATH")
    # The TMData sources for the OSD, comma separated. At least one is required:
    # given none, TMData reads its own default sources, which don't hold the OSD.
    osd_tmdata: Annotated[Tuple[str, ...], NoDecode] = Field(
        default=DEFAULT_OSD_TMDATA, min_length=1, alias="OSD_TMDATA"
    )

    # The SIMBAD servers to look up coordinates in, comma separated, in the order tried
    simbad_servers: Annotated[Tuple[str, ...], NoDecode] = Field(
        default=DEFAULT_SIMBAD_SERVERS, alias="SIMBAD_SERVERS"
    )

    @field_validator("osd_tmdata", "simbad_servers", mode="before")
    def _parse_comma_separated(cls, value: object) -> object:
        return _comma_separated(value)

    # Sub-models
    oda: ODAConfig = Field(default_factory=ODAConfig)
    auth: AuthConfig = Field(default_factory=AuthConfig)
    s3: S3Config = Field(default_factory=S3Config)  # type: ignore
    userportal: UserPortalConfig = Field(default_factory=UserPortalConfig)  # type: ignore
    groups: GroupNamesConfig = Field(default_factory=GroupNamesConfig)


SETTINGS: Settings | None = None


def get_settings() -> Settings:
    global SETTINGS  # noqa: PLW0603
    if SETTINGS is None:
        SETTINGS = Settings()
    return SETTINGS
