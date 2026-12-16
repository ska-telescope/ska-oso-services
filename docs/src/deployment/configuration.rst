.. _configuration:

Configuration
======================

The following environment variables are used to configure the application. They are set via a Kubernetes ConfigMap
with values coming from the Helm values.yaml. See :doc:`deployment_to_kubernetes`

Generally, if an variable default can be set in the application it will be. There are then also some defaults in the Helm values.
For more dynamic values that depend on the release name or namespace, the environment variables have a sensible default in the ConfigMap
but also can be overwritten via the values.yaml.

The ODA connection is configured these environment variables and corresponding Helm values, or a Kubernetes Secret - see :doc:`secret_management`.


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
     - Required
     - ``global.oda.postgres.host``
     - Optional - will fall back on: ``{{.Values.postgres.cluster}}.{{.Values.postgres.clusterNamespace}}.svc.{{ .Values.global.cluster_domain }}``
   * - PGUSER
     - The admin user of the PostgreSQL instance that the postgres ODA will connect to.
     - Optional - default: ``oda_admin``
     - ``global.oda.postgres.user``
     - Optional - no default in chart
   * - PGPASSWORD
     - The admin password of the PostgreSQL instance that the postgres ODA will connect to.
     - Required
     - Pulled from Vault - see :doc:`secret_management`
     -
   * - PGPORT
     - The port of the PostgreSQL instance that the postgres ODA will connect to.
     - Optional - default: ``5432``
     - ``global.oda.postgres.port``
     - Optional -  default: ``5432``
   * - PGDATABASE
     - The name of the database within a PostgreSQL instance that the postgres ODA will connect to.
     - Optional - default: ``oda``
     - ``global.oda.postgres.database``
     - Optional - no default in chart (overwritten in the Makefile)
   * - AWS_ACCESS_KEY_ID
     - The aws server public key used to connect to the AWS account. Used by PHT to work with S3.
     - Required
     - Pulled from Vault - see :doc:`secret_management`
     -
   * - AWS_SECRET_ACCESS_KEY
     - The aws server secret key used to connect to the AWS account. Used by PHT to work with S3.
     - Required
     - Pulled from Vault - see :doc:`secret_management`
     -
   * - AWS_PHT_BUCKET_NAME
     - The aws S3 buket name used by PHT.
     - Required
     - Pulled from Vault - see :doc:`secret_management`
     -
   * - PHT_EMAIL_USER
     - The address used by the PHT to send email with invitations to proposals.
     - Required
     - Pulled from Vault - see :doc:`secret_management`
     -
   * - PHT_EMAIL_PASSWORD
     - The password to for the PHT_EMAIL_USER.
     - Required
     - Pulled from Vault - see :doc:`secret_management`
     -
   * - OSO_CLIENT_SECRET
     - client secret for oso services
     - Required
     - Pulled from Vault - see :doc:`secret_management`
     -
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
