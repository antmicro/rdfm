import tarfile
import json

from api.v1.middleware import (
    management_upload_package_api,
    get_scopes_for_upload_package,
    check_permission,
    add_permissions_for_new_resource,
)
from rdfm.permissions import (
    READ_PERMISSION,
    DELETE_PERMISSION,
    PACKAGE_RESOURCE,
)
from flask import request, abort, send_from_directory, Blueprint, current_app
from pathlib import Path
import storage
import hashlib
import traceback
import datetime
import models.package
import tempfile
import server
import configuration
from api.v1.common import api_error
from rdfm.schema.v1.packages import Package
from api.v1.middleware import public_api
from rdfm.schema.v1.packages import META_STORAGE_DIRECTORY
import auth.download_token
import logging

log = logging.getLogger(__name__)


packages_blueprint: Blueprint = Blueprint("rdfm-server-packages", __name__)


def metadata_contains_reserved_keys(metadata: dict[str, str]) -> bool:
    """Verify whether the user-provided metadata is legal, i.e does not
    contain any forbidden names.
    """
    return any([key.startswith("rdfm.storage.") for key in metadata])


def model_to_schema(package: models.package.Package) -> Package:
    """Convert a database model to the schema model"""
    return Package(
        id=package.id,
        created=package.created,
        sha256=package.sha256,
        driver=package.driver,
        metadata=package.info,
    )


@packages_blueprint.route("/api/v1/packages")
@check_permission(PACKAGE_RESOURCE, READ_PERMISSION)
def fetch_packages():
    """Fetch a list of packages uploaded to the server

    :status 200: no error
    :status 401: user did not provide authorization data,
                 or the authorization has expired

    :>jsonarr integer id: package identifier
    :>jsonarr string created: UTC creation date (RFC822)
    :>jsonarr string sha256: sha256 of the uploaded package
    :>jsonarr string driver: storage driver used to store the package
    :>jsonarr dict[str, str] metadata: package metadata (key/value pairs)


    **Example Request**

    .. sourcecode:: http

        GET /api/v1/packages HTTP/1.1
        Accept: application/json, text/javascript


    **Example Response**

    .. sourcecode:: http

        HTTP/1.1 200 OK
        Content-Type: application/json

        [
            {
                "created": "Thu, 17 Aug 2023 10:41:08 GMT",
                "id": 1,
                "metadata": {
                    "rdfm.hardware.devtype": "dummydevice",
                    "rdfm.software.version": "v10",
                    "rdfm.storage.local.length": 4194304,
                    "rdfm.storage.local.uuid": "6f7483ac-5cde-467f-acf7-39e4b397e313"
                },
                "driver": "local",
                "sha256": "4e415854e6d0cf9855b2290c02638e8651537989b8862ff9c9cb91b8d956ea06"
            }
        ]
    """  # noqa: E501
    try:
        packages = server.instance._packages_db.fetch_all()
        return Package.Schema().dump(
            [model_to_schema(package) for package in packages], many=True
        ), 200
    except Exception as e:
        traceback.print_exc()
        log.error("Exception during package fetch: %s", repr(e))
        return {}, 500


@packages_blueprint.route("/api/v1/packages", methods=["POST"])
@management_upload_package_api
@add_permissions_for_new_resource(PACKAGE_RESOURCE)
def upload_package(scopes: list[str] = []):
    """Upload an update package.

    Uploads an update package to the server.
    Remaining key/value pairs in the form request are used as
    metadata for the artifact.

    If required, an additional storage directory can be specified that
    indicates the directory within server-side storage that the package
    is placed in.

    :form file: binary contents of the package
    :form rdfm.software.version: required: software version of the package
    :form rdfm.hardware.devtype: required: compatible device type
    :form rdfm.storage.directory: optional: storage directory specific to the current storage driver
    :form `...`: remaining package metadata

    :status 200: no error, package was uploaded
    :status 400: provided metadata contains keys reserved by RDFM
                 or a file was not provided
    :status 401: user did not provide authorization data,
                 or the authorization has expired
    :status 403: user was authorized, but did not have permission
                 to upload packages


    **Example Request**

    .. sourcecode:: http

        POST /api/v1/packages HTTP/1.1
        Accept: */*
        Content-Length: 4194738
        Content-Type: multipart/form-data; boundary=------------------------0f8f9642db3a513e

        --------------------------0f8f9642db3a513e
        Content-Disposition: form-data; name="rdfm.software.version"

        v10
        --------------------------0f8f9642db3a513e
        Content-Disposition: form-data; name="rdfm.hardware.devtype"

        dummydevice
        --------------------------0f8f9642db3a513e
        Content-Disposition: form-data; name="file"; filename="file.img"
        Content-Type: application/octet-stream

        <file contents>
        --------------------------0f8f9642db3a513e--


    **Example Response**

    .. sourcecode:: http

        HTTP/1.1 200 OK
        Content-Type: application/json
    """  # noqa: E501
    try:
        conf: configuration.ServerConfig = current_app.config["RDFM_CONFIG"]
        driver_name = conf.storage_driver

        meta = request.form.to_dict()
        storage_directory = None
        if META_STORAGE_DIRECTORY in meta:
            storage_directory = meta.pop(META_STORAGE_DIRECTORY)
        if metadata_contains_reserved_keys(meta):
            return api_error("provided metadata contains reserved key", 400)

        if "file" not in request.files:
            return api_error("missing package file", 400)

        driver = storage.driver_by_name(driver_name, conf)
        if driver is None:
            return api_error("invalid storage driver", 500)

        sha256 = ""
        with tempfile.NamedTemporaryFile("wb+") as f:
            request.files["file"].save(f.name)

            # Verification of the artifact type
            # The artifact is a .tar file containing a 'header.tar' file,
            # which is also a .tar file that contains a 'header-info' JSON.
            # In case the artifact is not a standard RDFM artifact
            # we're checking permissions for non-standard packages
            authorized, req_scopes = is_authorized_to_upload(f, scopes, conf)
            if not authorized:
                return api_error(
                    "user does not have permission to upload this " +
                    "package type. One of the scopes is required: " +
                    ", ".join([str(i) for i in req_scopes]),
                    403
                )
            success = driver.upsert(meta, f.name, storage_directory)
            if not success:
                return api_error("could not store artifact", 500)
            sha256 = hashlib.file_digest(f, "sha256").hexdigest()

        package = models.package.Package()
        package.created = datetime.datetime.utcnow()
        package.info = meta
        package.driver = driver_name
        package.sha256 = sha256
        success = server.instance._packages_db.create(package)
        if not success:
            return api_error("could not create package", 500)

        return Package.Schema().dump(model_to_schema(package)), 200

    except Exception as e:
        traceback.print_exc()
        log.error("Exception during package upload: %s", repr(e))
        return {}, 500


def is_authorized_to_upload(file, scopes: list[str],
                            conf: configuration.ServerConfig) -> bool:
    if conf.disable_api_auth:
        return (True, [])
    artifact_types = []
    try:
        package_tar = tarfile.open(file.name)
        header_io = package_tar.extractfile('header.tar')
        header_tar = tarfile.open(fileobj=header_io)
        header_info_io = header_tar.extractfile('header-info')
        header_info_json = json.load(header_info_io)
        for payload in header_info_json['payloads']:
            artifact_types.append(payload['type'])
    except (tarfile.ReadError, KeyError):
        artifact_types.append('nonstandard')
    # Checking if the user any of the required scopes
    # for every payload
    required_scopes = list(map(get_scopes_for_upload_package, artifact_types))
    if not all(
            any(scope in required_scope for scope in scopes)
            for required_scope in required_scopes):
        return (False, required_scopes)
    return (True, required_scopes)


@packages_blueprint.route("/api/v1/packages/<int:identifier>/download", methods=["GET"])
@check_permission(PACKAGE_RESOURCE, READ_PERMISSION)
def download_package(identifier: int):
    """Create a download link for a given package. The link expires after an hour.

    :param identifier: package identifier
    :status 200: no error
    :status 401: user did not provide authorization data,
                 or the authorization has expired
    :status 403: user was authorized, but did not have permission
                 to download packages
    :status 404: specified package does not exist

    :>json string download_url: the generated download link

    **Example Request**

    .. sourcecode:: http

        GET /api/v1/packages/1/download HTTP/1.1
        Accept: application/json, text/javascript


    **Example Response**

    .. sourcecode:: http

        HTTP/1.1 200 OK
        Content-Type: application/json

        {
            "download_url": "http://rdfm-server:5000/local_storage/073a9de3-ced4-4089-a5fa-81953781c0e6"
        }
    """  # noqa: E501

    try:
        pkg = server.instance._packages_db.fetch_one(identifier)
        if pkg is None:
            return api_error("specified package does not exist", 404)

        conf: configuration.ServerConfig = current_app.config["RDFM_CONFIG"]
        driver = storage.driver_by_name(pkg.driver, conf)
        if driver is None:
            return api_error("invalid storage driver", 500)

        link_expiry_time = 3600

        return {
            "id": identifier,
            "download_url": driver.generate_url(pkg.info, link_expiry_time)
        }, 200

    except Exception as e:
        traceback.print_exc()
        log.error("Exception when generating package download link: %s", repr(e))
        return {}, 500


@packages_blueprint.route("/api/v1/packages/<int:identifier>", methods=["GET"])
@check_permission(PACKAGE_RESOURCE, READ_PERMISSION)
def fetch_package(identifier: int):
    """Fetch information about a single package given by the specified ID

    :param identifier: package identifier
    :status 200: no error
    :status 401: user did not provide authorization data,
                 or the authorization has expired
    :status 404: specified package does not exist

    :>json integer id: package identifier
    :>json string created: UTC creation date (RFC822)
    :>json string sha256: sha256 of the uploaded package
    :>json string driver: storage driver used to store the package
    :>json dict[str, str] metadata: package metadata (simple key/value pairs)


    **Example Request**

    .. sourcecode:: http

        GET /api/v1/packages/1 HTTP/1.1
        Accept: application/json, text/javascript


    **Example Response**

    .. sourcecode:: http

        HTTP/1.1 200 OK
        Content-Type: application/json

        {
            "created": "Thu, 17 Aug 2023 10:41:08 GMT",
            "id": 1,
            "metadata": {
                "rdfm.hardware.devtype": "dummydevice",
                "rdfm.software.version": "v10",
                "rdfm.storage.local.length": 4194304,
                "rdfm.storage.local.uuid": "6f7483ac-5cde-467f-acf7-39e4b397e313"
            },
            "driver": "local",
            "sha256": "4e415854e6d0cf9855b2290c02638e8651537989b8862ff9c9cb91b8d956ea06"
        }
    """  # noqa: E501
    try:
        pkg = server.instance._packages_db.fetch_one(identifier)
        if pkg is None:
            return api_error("specified package does not exist", 404)

        return Package.Schema().dump(model_to_schema(pkg)), 200
    except Exception as e:
        traceback.print_exc()
        log.error("Exception during package fetch: %s", repr(e))
        return {}, 500


@packages_blueprint.route(
    "/api/v1/packages/<int:identifier>", methods=["DELETE"]
)
@check_permission(PACKAGE_RESOURCE, DELETE_PERMISSION)
def delete_package(identifier: int):
    """Delete the specified package

    Deletes the specified package from the server and from the
    underlying storage.
    The package can only be deleted if it's not assigned to any
    group.

    :param identifier: package identifier
    :status 200: no error
    :status 401: user did not provide authorization data,
                 or the authorization has expired
    :status 403: user was authorized, but did not have permission
                 to delete packages
    :status 404: specified package does not exist
    :status 409: package is assigned to a group and cannot
                 be deleted


    **Example Request**

    .. sourcecode:: http

        DELETE /api/v1/packages/1 HTTP/1.1

    **Example Response**

    .. sourcecode:: http

        HTTP/1.1 200 OK
    """
    try:
        package = server.instance._packages_db.fetch_one(identifier)
        if package is None:
            return api_error("specified package does not exist", 404)

        # The delete may fail because the package is assigned to a group
        if not server.instance._packages_db.delete(identifier):
            return api_error(
                "delete failed, the package is assigned to at least one group",
                409,
            )

        conf: configuration.ServerConfig = current_app.config["RDFM_CONFIG"]
        driver = storage.driver_by_name(package.driver, conf)
        if driver is None:
            return api_error("delete failed", 500)
        driver.delete(package.info)

        return {}, 200
    except Exception as e:
        traceback.print_exc()
        log.error("Exception during package fetch: %s", repr(e))
        return api_error("delete failed", 500)


@packages_blueprint.route("/local_storage/<path:name>")
@public_api
def fetch_local_package(name: str):
    """Endpoint for exposing local package storage.

    **WARNING: Local storage should not be used in production deployment,
    only for local testing!**
    This will be disabled in the future for non-prod configurations.

    :param name: identifier (UUID) of the package object in local storage
    :status 200: no error
    :status 401: token missing or invalid
    :status 403: token does not match requested resource or link expired
    :status 404: specified package does not exist
    """
    token = auth.download_token.decode_and_verify_token(request.args.get("token", ""))
    if token is None:
        abort(401)
    if token.object_id != name:
        abort(403)
    conf: configuration.ServerConfig = current_app.config["RDFM_CONFIG"]
    storage_location = Path(conf.package_dir).resolve()
    package = (storage_location / name).resolve()
    if not package.is_relative_to(storage_location):
        abort(404)

    return send_from_directory(str(package.parent), str(package.name))
