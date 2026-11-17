from typing import Optional
import os
import logging

log = logging.getLogger(__name__)


""" Name of the environment variable providing the JWT secret """
ENV_TOKEN_NAME = "JWT_SECRET"
""" Configuration for the storage type """
ENV_STORAGE_DRIVER = "RDFM_STORAGE_DRIVER"
""" S3-specific environment variables """
ENV_S3_URL = "RDFM_S3_URL"
ENV_S3_ACCESS_KEY_ID = "RDFM_S3_ACCESS_KEY_ID"
ENV_S3_SECRET_ACCESS_KEY = "RDFM_S3_ACCESS_SECRET_KEY"
ENV_S3_USE_V4_SIGNATURE = "RDFM_S3_USE_V4_SIGNATURE"
ENV_S3_REGION_NAME = "RDFM_S3_REGION_NAME"
ENV_S3_BUCKET = "RDFM_S3_BUCKET"
""" Azure Blob Storage-specific environment variables """
ENV_AZURE_STORAGE_ACCOUNT = "RDFM_AZURE_STORAGE_ACCOUNT"
ENV_AZURE_CONTAINER = "RDFM_AZURE_CONTAINER"
ENV_AZURE_ACCOUNT_KEY = "RDFM_AZURE_ACCOUNT_KEY"
ENV_AZURE_BLOB_URL = "RDFM_AZURE_BLOB_URL"
""" List of valid storage types for packages that the server supports.
    These values should match the ones found in`storage.driver_by_name`.
"""
ALLOWED_STORAGE_DRIVERS = ["local", "s3", "azure"]

ENV_OAUTH_URL = "RDFM_OAUTH_URL"
ENV_OAUTH_CLIENT_ID = "RDFM_OAUTH_CLIENT_ID"
ENV_OAUTH_CLIENT_SECRET = "RDFM_OAUTH_CLIENT_SEC"

ENV_HOSTNAME = "RDFM_HOSTNAME"
ENV_API_PORT = "RDFM_API_PORT"

ENV_FRONTEND_APP_URL = "RDFM_FRONTEND_APP_URL"
ENV_INCLUDE_FRONTEND_ENDPOINT = "RDFM_INCLUDE_FRONTEND_ENDPOINT"

ENV_ENABLE_KAFKA_INTEGRATION = "RDFM_ENABLE_KAFKA_INTEGRATION"
ARG_ENABLE_KAFKA_INTEGRATION = "--enable-pubsub"
ENV_DEV_BOOTSTRAP_SERVERS = "RDFM_DEV_BOOTSTRAP_SERVERS"
ENV_MGMT_BOOTSTRAP_SERVERS = "RDFM_MGMT_BOOTSTRAP_SERVERS"
ENV_MGMT_AUTH_URL = "RDFM_PUBSUB_MGMT_AUTH_URL"
ENV_MGMT_OAUTH_CLIENT_ID = "RDFM_PUBSUB_MGMT_OAUTH_CLIENT_ID"
ENV_MGMT_OAUTH_CLIENT_SECRET = "RDFM_PUBSUB_MGMT_OAUTH_CLIENT_SEC"
ENV_MGMT_OAUTH_AUDIENCE = "RDFM_PUBSUB_MGMT_OAUTH_AUDIENCE"
ENV_CA_CERT = "RDFM_CA_CERT"


class ServerConfig:
    """Server configuration"""

    """ Hostname/IP address of the RDFM server

    Example: rdfm.example.com
             127.0.0.1
    """
    hostname: str

    """ Device socket port """
    port: int

    """ HTTP API port """
    http_port: int

    """ Should SSL be enabled for the API and device socket?
    """
    encrypted: bool

    """ Path to the server's CA Certificate, used only when SSL is enabled """
    cert: str

    """ Path to the server's private key, used only when SSL is enabled """
    key: str

    """ Database connection string """
    db_conn: str

    """ Path to the file transfer cache directory """
    cache_dir: str

    """ JWT secret key, do not expose this value anywhere! """
    jwt_secret: str

    """ Storage directory for packages when using (the default) local
        package driver
    """
    package_dir: str

    """ Storage driver to use
    """
    storage_driver: str

    """ Override the default S3 endpoint URL

    This allows to override the default S3 endpoint when using an alternate
    S3-compatible object storage (for example, MinIO).
    """
    s3_url: Optional[str]

    """ Access Key ID for storing packages on S3
    """
    s3_access_key_id: Optional[str]

    """ Secret Access Key for storing packages on S3
    """
    s3_secret_access_key: Optional[str]

    """ Bucket name for storing packages on S3
    """
    s3_bucket_name: Optional[str]

    """ Should Signature Version 4 Authentication be used for S3 access?
    """
    s3_use_v4_signature: Optional[bool]

    """ Name of the region in which the S3 bucket is located
    """
    s3_region_name: Optional[str]

    """ Name of the Azure storage account for storing packages
    """
    azure_storage_account: Optional[str]

    """ Name of the blob container for storing packages on Azure
    """
    azure_container: Optional[str]

    """ Shared key of the Azure storage account

    When not set, the server authenticates with Microsoft Entra ID instead
    (`DefaultAzureCredential`: a managed identity, workload identity or
    environment credentials) and signs links with user delegation keys.
    """
    azure_account_key: Optional[str]

    """ Override the default Azure Blob Storage endpoint URL

    This allows to use an emulator such as Azurite, for example
    `http://127.0.0.1:10000/devstoreaccount1`.
    """
    azure_blob_url: Optional[str]

    """ Should API auth be disabled?
        WARNING: This disables ALL authentication on the exposed API.
        DO NOT USE OUTSIDE A DEVELOPMENT ENVIRONMENT!
    """
    disable_api_auth: bool

    """ Determines whether new device registration requests should be accepted.
        This should be disabled if server is available over the public internet.
    """
    enable_new_auth_requests: bool

    """ URL to OAuth2 login endpoint.
        This is used to redirect user to the OAuth2 login page
        to authenticate.
    """
    oauth_login_url: str

    """ URL to OAuth2 logout endpoint.
        This is used to redirect user to the OAuth2 logout page
        to de-authenticate and clear the session.
    """
    oauth_logout_url: str

    """ URL to the frontend application
        This is used for authentication handling and redirection
        after login/logout. If the frontend application is not server
        on a dedicated endpoint, this value is not used.
    """
    frontend_app_url: str

    """ URL to an RFC 7662-compatible OAuth2 Token Introspection endpoint.
        This is used to validate tokens from requests coming to the server API.
    """
    token_introspection_url: str

    """ When authentication is required to access token introspection,
        this defines the client_id that will be attached in the
        basic authorization header when making an introspection
        request.
    """
    token_introspection_client_id: str

    """ When authentication is required to access token introspection,
        this defines the client_secret that will be attached in the
        basic authorization header when making an introspection
        request.
    """
    token_introspection_client_secret: str

    """ Determines whether the RDFM management server integration with
        Kafka is enabled.
    """
    enable_pubsub: bool = False

    """ Path to the Root CA certificate, used only when SSL is enabled
        to establish a secure conection with a Kafka broker.
    """
    cacert: Optional[str] = None

    """ URL to an OpenID Connect authentication endpoint which returns
        a token that can be introspected. This is required when integration
        with Kafka is enabled.
    """
    token_auth_url: Optional[str] = None

    """ When integration with Kafka is enabled, this defines
        the client_id that will be attached to authentication
        requests made to token_auth_url. If integration with
        Kafka is enabled and this is set to None, the server
        will fallback to using token_introspection_client_id.
    """
    token_auth_client_id: Optional[str] = None

    """ When integration with Kafka is enabled, this defines
        the client_secret that will be attached to authentication
        requests made to token_auth_url. If integration with
        Kafka is enabled and this is set to None, the server
        will fallback to using token_introspection_client_secret.
    """
    token_auth_client_secret: Optional[str] = None

    """ Audience that introspects the client_id and client_secret during
        authentication on a Kafka cluster.
    """
    token_auth_audience: Optional[str] = None

    """ A bootstrap servers string used to connect to management endpoints
        on a Kafka cluster. Used by the server for administrative tasks
        such as provisioning topics and settings ACLs on a cluster.
    """
    mgmt_bootstrap_servers: Optional[str] = None

    """ A bootstrap servers string used to connect to device endpoints
        on a Kafka cluster. Used by devices which want to produce to topics.
        This string should be given to already authenticated RDFM devices that are
        also authorized to write to their topic on a Kafka cluster.
    """
    dev_bootstrap_servers: Optional[str] = None

    """ (DEBUG FLAG) Instruct the server to create mock data in the
        database when starting. DO NOT USE, for testing purposes only!
    """
    create_mocks: bool = False

    """ Enables server debug mode. This currently causes all requests
        to be logged to the server's stdout. DO NOT USE IN PRODUCTION!
    """
    debug: bool = False

    """ Determines whether frontend application should be served on
        a dedicated endpoint.
    """
    include_frontend: bool = False

    """ Disables CORS checks for development purposes
        DO NOT USE OUTSIDE A DEVELOPMENT ENVIRONMENT!
    """
    disable_cors: bool = False


def try_get_env(key: str, help_text: str) -> Optional[str]:
    """Wraps an environment variable read

    This function is a wrapper for environment variable reads.
    If the specified envvar does not exist, a user-friendly error
    message is printed indicating which environment variable is
    expected to be present.

    Args:
        key: environment variable name
        help_text: user friendly help text describing the variable

    Returns:
        None, if the environment variable is missing
        str,  the environment variable value if it exists
    """
    if key not in os.environ:
        log.error("Required environment variable missing: %s (%s)", key, help_text)
        return None
    return os.environ[key]


def parse_from_environment(config: ServerConfig) -> bool:
    """Parses server configuration from the environment

    The passed `config` structure is updated with configuration
    values from the environment.

    Args:
        config: config structure to update with new values

    Returns:
        True,  if all required environment variables are present and
               have valid values
        False, if a required environment configuration variable was not
               provided, or it's value is invalid
    """
    jwt_secret = try_get_env(ENV_TOKEN_NAME, "JWT secret key")
    if jwt_secret is None:
        return False
    config.jwt_secret = jwt_secret

    if not hasattr(config, "hostname"):
        if (hostname := try_get_env(ENV_HOSTNAME, "Hostname")) is None:
            return False
        config.hostname = hostname

    if not hasattr(config, "http_port"):
        if (http_port := try_get_env(ENV_API_PORT, "HTTP API port")) is None:
            return False
        try:
            config.http_port = int(http_port)
        except ValueError:
            log.error("Invalid port specified: %s", http_port)
            return False

    config.storage_driver = os.environ.get(ENV_STORAGE_DRIVER, "local")
    if config.storage_driver not in ALLOWED_STORAGE_DRIVERS:
        log.error(
            "Invalid storage driver: got %s, expected one of: %s",
            config.storage_driver,
            ALLOWED_STORAGE_DRIVERS,
        )
        return False

    if config.storage_driver == "s3":
        config.s3_url = os.environ.get(ENV_S3_URL, None)
        config.s3_use_v4_signature = (
            os.environ.get(ENV_S3_USE_V4_SIGNATURE, "False").lower() == "true"
        )
        config.s3_region_name = os.environ.get(ENV_S3_REGION_NAME, None)

        config.s3_access_key_id = try_get_env(
            ENV_S3_ACCESS_KEY_ID, "S3 Access Key ID"
        )
        config.s3_secret_access_key = try_get_env(
            ENV_S3_SECRET_ACCESS_KEY, "S3 Secret Access Key"
        )
        config.s3_bucket_name = try_get_env(ENV_S3_BUCKET, "S3 Bucket name")
        if None in [
            config.s3_access_key_id,
            config.s3_secret_access_key,
            config.s3_bucket_name,
        ]:
            return False

    if config.storage_driver == "azure":
        config.azure_account_key = os.environ.get(ENV_AZURE_ACCOUNT_KEY, None)
        config.azure_blob_url = os.environ.get(ENV_AZURE_BLOB_URL, None)

        config.azure_storage_account = try_get_env(
            ENV_AZURE_STORAGE_ACCOUNT, "Azure storage account name"
        )
        config.azure_container = try_get_env(
            ENV_AZURE_CONTAINER, "Azure blob container name"
        )
        if None in [
            config.azure_storage_account,
            config.azure_container,
        ]:
            return False

    if config.disable_cors and config.include_frontend:
        log.error(
            "Cannot disable CORS and include the frontend application "
            "at the same time."
        )
        return False

    if not config.include_frontend:
        if ENV_FRONTEND_APP_URL not in os.environ:
            log.warning(
                "Environment variable missing: %s, "
                "this is required in order to use the frontend application",
                ENV_FRONTEND_APP_URL,
            )
            config.frontend_app_url = None
        else:
            config.frontend_app_url = os.environ[ENV_FRONTEND_APP_URL]

    # Token Introspection variables are only required when running
    # with authentication enabled.
    if not config.disable_api_auth:
        oauth_url = try_get_env(
            ENV_OAUTH_URL, "RFC 7662 Token Introspection endpoint"
        )
        oauth_client_id = try_get_env(
            ENV_OAUTH_CLIENT_ID,
            "OAuth2 client_id to authenticate introspection requests",
        )
        oauth_client_secret = try_get_env(
            ENV_OAUTH_CLIENT_SECRET,
            "OAuth2 client_secret to authenticate introspection requests",
        )
        if None in [
            oauth_url,
            oauth_client_id,
            oauth_client_secret,
        ]:
            return False
        else:
            config.token_introspection_url = str(oauth_url)
            config.token_introspection_client_id = str(oauth_client_id)
            config.token_introspection_client_secret = str(oauth_client_secret)

    if ENV_ENABLE_KAFKA_INTEGRATION in os.environ:
        config.enable_pubsub = True

    if config.enable_pubsub:
        url = try_get_env(
                ENV_MGMT_AUTH_URL,
                "OpenID token endpoint",
        )
        dev = try_get_env(
                ENV_DEV_BOOTSTRAP_SERVERS,
                "bootstrap servers for devices to connect to",
        )
        mgmt = try_get_env(
                ENV_MGMT_BOOTSTRAP_SERVERS,
                "bootstrap servers for admin clients to connect to",
        )
        audience = try_get_env(
                ENV_MGMT_OAUTH_AUDIENCE,
                "audience client for intropsecting the rdfm server",
        )
        cacert = try_get_env(
                ENV_CA_CERT,
                "CA certificate for admin client to use",
        )

        if None in (dev, mgmt):
            return False
        config.dev_bootstrap_servers = str(dev)
        config.mgmt_bootstrap_servers = str(mgmt)

        if config.encrypted:
            if cacert is None:
                return False
            else:
                config.cacert = str(cacert)
        if not config.disable_api_auth:
            if None in (url, audience):
                return False
            else:
                config.token_auth_url = str(url)
                config.token_auth_audience = str(audience)

        if not config.disable_api_auth:
            # Fallback to introspection id/secret if standalone client for Kafka auth not configured
            config.token_auth_client_id = str(
                    os.environ.get(
                        ENV_MGMT_OAUTH_CLIENT_ID,
                        config.token_introspection_client_id,
                    )
            )
            config.token_auth_client_secret = str(
                    os.environ.get(
                        ENV_MGMT_OAUTH_CLIENT_SECRET,
                        config.token_introspection_client_secret,
                    )
            )

    return True
