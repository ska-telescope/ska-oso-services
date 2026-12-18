.. _configuration:

Configuration
======================

The following environment variables are used to configure the application. They are set by Kubernetes ConfigMaps and Secrets,
with values coming from the Helm chart. See :doc:`deployment_to_kubernetes`.

Some settings are optional because defaults are defined in the application code.
Settings without code defaults must be provided by Helm values, Vault-backed secrets,
or an existing Kubernetes Secret. See :doc:`secret_management`.


.. list-table:: Environment variables used by ska-oso-services
   :widths: 10 10 10 10 10
   :header-rows: 1

   * - Environment variable
     - Description
     - Required/optional in the application
     - Corresponding Helm value
     - Required/optional in the Helm chart
   * - PGHOST
     - The address of the PostgreSQL instance that the postgres ODA will connect to.
     - Optional - default: ``localhost``
     - ``global.oda.postgres.host``
     - Optional - will fall back on: ``{{.Values.postgres.cluster}}.{{.Values.postgres.clusterNamespace}}.svc.{{ .Values.global.cluster_domain }}``
   * - PGPORT
     - The port of the PostgreSQL instance that the postgres ODA will connect to.
     - Optional - default: ``5432``
     - ``global.oda.postgres.port``
     - Optional - default: ``5432``
   * - PGDATABASE
     - The name of the database within a PostgreSQL instance that the postgres ODA will connect to.
     - Optional - default: ``oda``
     - ``global.oda.postgres.database``
     - Optional - no chart default (typically set by deployment tooling)
   * - PGUSER
     - The admin user of the PostgreSQL instance that the postgres ODA will connect to.
     - Optional - default: ``oda_admin``
     - ``global.oda.postgres.user``
     - Optional - no default in chart
   * - PGPASSWORD
     - The admin password of the PostgreSQL instance that the postgres ODA will connect to.
     - Optional - default: ``""``
     - Pulled from Vault - see :doc:`secret_management`
     -
   * - SKA_AUTH_AUDIENCE
     - Comma-separated list of accepted JWT audience values.
     - Optional - default: ``live:pht,live:odt,api://e4d6bb9b-cdd0-46c4-b30a-d045091b501b``
     - ``rest.authAudiences``
     - Optional - chart default provided
   * - PIPELINE_TESTS_DEPLOYMENT
     - Enables pipeline test auth behavior.
     - Optional - default: ``False``
     - ``pipeline_test_deployment``
     - Optional - default: ``false``
   * - USER_PORTAL_BASE_URL
     - The base URL for the SKAO User Portal in this environment.
     - Required
     - ``rest.userPortalBaseUrl``
     - Required - default: ``"https://userportal.skao.int.example"``
   * - USER_PORTAL_TOKEN_URL
     - OAuth2 token endpoint for the client-credentials grant used to call the User Portal. Tokens are cached and refreshed shortly before they expire.
     - Required
     - ``rest.userPortalTokenUrl``
     - Optional - default: ``"https://iam-1.staging.devx.skao.int/token"``
   * - USER_PORTAL_CLIENT_ID
     - OAuth2 client ID for the User Portal client-credentials grant. Not secret.
     - Required
     - ``rest.userPortalClientId``
     - Optional - default: ``"80e7100b-6ada-486a-b82c-8a159ddeda4d"`` (non-production client)
   * - USER_PORTAL_CLIENT_SECRET
     - OAuth2 client secret for the User Portal client-credentials grant.
     - Required
     - Pulled from Vault key ``PHT_USER_PORTAL_CLIENT_SECRET`` - see :doc:`secret_management`
     -
   * - USER_PORTAL_TOKEN_SCOPE
     - Space-separated scopes to request in the client-credentials grant. The portal checks a scope per route; the
       default covers the routes ska-oso-services calls.
     - Required
     - ``rest.userPortalTokenScope``
     - Optional - default: ``"portal:users.read portal:groups.read portal:groups.write portal:invites.read portal:invites.write"``
   * - USER_PORTAL_TOKEN_AUDIENCE
     - Audience to request in the client-credentials grant: ``test:portal`` for non-production User Portal
       instances, ``live:portal`` for production.
     - Required
     - ``rest.userPortalTokenAudience``
     - Optional - default: ``"test:portal"``
   * - USER_PORTAL_TIMEOUT
     - How long to wait (in seconds) before User Portal API requests time out.
     - Optional - default: ``10``
     - ``rest.userPortalTimeout``
     - Optional - default: ``10``
   * - PHT_GROUP_BASE
     - Name of a proposal's or panel's members group, with ``{skuid}`` standing for its ID.
     - Optional - default: ``"app:pht:{skuid}"``
     - ``rest.groupNames.base``
     - Optional - default: ``"app:pht:{skuid}"``
   * - PHT_GROUP_COI_SUFFIX
     - Appended to the base name for a proposal's group of Co-Investigators with edit rights. Must be a subgroup path starting with ``/``, e.g. ``/coi``.
     - Optional - default: ``"/w"``
     - ``rest.groupNames.coiSuffix``
     - Optional - default: ``"/w"``
   * - PHT_GROUP_PI_SUFFIX
     - Appended to the base name for a proposal's group of Principal Investigators. Must be a subgroup of the CoI suffix, e.g. ``/coi/pi``.
     - Optional - default: ``"/w/a"``
     - ``rest.groupNames.piSuffix``
     - Optional - default: ``"/w/a"``
   * - PHT_GROUP_CHAIR_SUFFIX
     - Appended to the base name for a panel's group of chairs. Must be a subgroup path starting with ``/``, e.g. ``/chair``.
     - Optional - default: ``"/w/a"``
     - ``rest.groupNames.chairSuffix``
     - Optional - default: ``"/w/a"``
   * - LOG_LEVEL
     - Application log level.
     - Optional - default: ``INFO``
     - ``rest.logLevel``
     - Optional - default: ``INFO``
   * - PRODUCTION
     - Whether the application is running in production mode.
     - Optional - default: ``False``
     -
     -
   * - API_PATH_PREFIX
     - Prefix for the API path.
     - Optional - default: ``""``
     - Computed from ingress values
     - Optional
   * - ENGINEERING_API_ENABLED
     - Whether the engineering API is enabled.
     - Optional - default: ``True``
     - ``rest.engineeringApiEnabled``
     - Optional - default: ``true``
   * - SDP_SCRIPT_TMDATA
     - TMData source URL for SDP Script metadata.
     - Optional - default: ``None``
     - ``global.oso.sdp_tmdata``
     - Optional - chart default provided
   * - AWS_ACCESS_KEY_ID
     - The aws server public key used to connect to the AWS account. Used by PHT to work with S3.
     - Optional - default: ``None``
     - Pulled from Vault - see :doc:`secret_management`
     -
   * - AWS_SECRET_ACCESS_KEY
     - The aws server secret key used to connect to the AWS account. Used by PHT to work with S3.
     - Optional - default: ``None``
     - Pulled from Vault - see :doc:`secret_management`
     -
   * - AWS_SESSION_TOKEN
     - Optional AWS session token when temporary credentials are used.
     - Optional - default: ``None``
     - Pulled from Vault - see :doc:`secret_management`
     -
   * - AWS_PHT_BUCKET_NAME
     - The S3 bucket name used by PHT.
     - Required
     - Pulled from Vault - see :doc:`secret_management`, or ``s3ServiceAccount.bucketName`` with EKS Pod Identity
     -
   * - AWS_REGION
     - The S3 region used by PHT.
     - Required
     - Pulled from Vault - see :doc:`secret_management`, or ``s3ServiceAccount.region`` with EKS Pod Identity
     -
   * - PRESIGNED_URL_EXPIRY_TIME
     - Expiry time for S3 presigned URLs in seconds
     - Optional - default: ``60``
     -
     - Optional
   * - LOW_ITF_TMDATA
     - The TMData source for the SKA Low ITF array station data. 
     - Optional - if not set, or the source cannot be reached, the SKA Low ITF telescopes in the ODT configuration are ``null``
     - ``global.oso.low_itf_tmdata``
     - Optional - default: ``gitlab://gitlab.com/ska-telescope/aiv/ska-low-itf?main#tmdata``
   * - LOW_LAYOUT_TMDATA
     - The TMData source for the SKA Low layout, which holds the SKA Low station labels, e.g. ``S8-1`` for station 345.
     - Optional - if not set, or the source cannot be reached, the SKA Low stations in the ODT configuration are labelled by their ids
     - ``global.oso.low_layout_tmdata``
     - Optional - default: ``car:ska-telmodel-data?main#tmdata``
   * - LOW_LAYOUT_PATH
     - The path of the SKA Low layout within the ``LOW_LAYOUT_TMDATA`` source.
     - Optional - if the path is not in the source, the SKA Low stations in the ODT configuration are labelled by their ids
     - ``global.oso.low_layout_path``
     - Optional - default: ``instrument/ska1_low/layout/low-layout.json``
   * - OSD_TMDATA
     - Comma-separated TMData sources the OSD data is read from, e.g. a commit published to the CAR:
       ``car:ost/ska-ost-osd?~<commit SHA>#tmdata``. It is read once on startup, so a change, or new
       data published for OSD main, needs a restart.
     - Optional - default: ``car:ost/ska-ost-osd?main#tmdata``, OSD main as published to the CAR
     - ``global.oso.osd_tmdata`` (a list)
     - Optional - default: ``[]``, so the application default is used
   * - SIMBAD_SERVERS
     - Comma-separated SIMBAD servers that target coordinates are looked up in, tried in order until one can be reached.
       Any SIMBAD mirror that serves TAP at ``/simbad/sim-tap`` can be used.
     - Optional - default: ``simbad.cds.unistra.fr,simbad.harvard.edu,simbad.idia.ac.za``
     - ``rest.simbadServers`` (a list)
     - Optional - default: IDIA's mirror first, then CDS and Harvard, while the CDS server is unavailable
