"""
utils/db_client.py

Shared Databricks SDK client and config helpers for all app pages.
"""

import io
import logging
import os
import posixpath
import streamlit as st
from databricks.sdk import WorkspaceClient
from databricks.sdk.core import Config

_audit = logging.getLogger("zingg.audit")


def get_workspace_client() -> WorkspaceClient:
    """Returns a WorkspaceClient authenticated as the APP'S SERVICE PRINCIPAL
    (app authorization) -- required for cluster management, library
    installation, and writing notebooks into the Workspace"""
    return WorkspaceClient()


def get_current_user_email() -> str:
    """Returns the current user's email from the forwarded header, for
    display purposes."""
    return st.context.headers.get("X-Forwarded-Email", "")


def _user_can_manage_cluster(w: WorkspaceClient, cluster_id: str, user_email: str) -> bool:
    """Returns True only if the verified requesting user holds a manage-level
    permission on this specific cluster. Uses the app SP to read the ACL, then
    authorizes against the caller's verified identity."""
    try:
        acl = w.permissions.get(request_object_type="clusters", request_object_id=cluster_id)
    except Exception:
        return False
    for entry in (acl.access_control_list or []):
        if entry.user_name and entry.user_name.lower() == user_email.lower():
            for perm in (entry.all_permissions or []):
                if perm.permission_level and "MANAGE" in str(perm.permission_level):
                    return True
    return False


def list_clusters(w: WorkspaceClient, user_email: str):
    """Returns clusters that the VERIFIED requesting user (user_email, from the
    X-Forwarded-Email header) is entitled to manage. The app SP is used only to
    read permissions; results are filtered to the caller's own entitlements so
    the dropdown does not leak the SP's full cluster inventory."""
    clusters = []
    for c in w.clusters.list():
        if not _user_can_manage_cluster(w, c.cluster_id, user_email):
            continue
        clusters.append({
            "cluster_id": c.cluster_id,
            "name": c.cluster_name,
            "state": str(c.state) if c.state else "UNKNOWN",
            "spark_version": c.spark_version,
            "access_mode": str(getattr(c, "data_security_mode", "UNKNOWN")),
        })
    return clusters


def check_jar_installed(w: WorkspaceClient, cluster_id: str, jar_volume_path: str) -> bool:
    """Checks whether the Zingg OSS JAR is already installed on the given
    cluster. Returns True/False."""
    for lib_status in w.libraries.cluster_status(cluster_id):
        lib = lib_status.library
        if lib and lib.jar == jar_volume_path:
            return True
    return False


def install_jar(w: WorkspaceClient, cluster_id: str, jar_volume_path: str,
                bundled_jar_local_path: str = None, acting_user: str = "") -> None:
    """Installs the Zingg OSS JAR on a cluster authorized for the current user."""
    from databricks.sdk.service.compute import Library

    if bundled_jar_local_path:
        with open(bundled_jar_local_path, "rb") as f:
            content = f.read()
        w.files.upload(jar_volume_path, io.BytesIO(content), overwrite=True)
    _audit.info("action=install_jar user=%s cluster_id=%s jar=%s", acting_user or "<unknown>", cluster_id, jar_volume_path)
    w.libraries.install(cluster_id=cluster_id, libraries=[Library(jar=jar_volume_path)])


def restart_cluster(w: WorkspaceClient, cluster_id: str, acting_user: str = "") -> str:
    """Starts a cluster authorized for the current user."""
    _audit.info("action=start_cluster user=%s cluster_id=%s", acting_user or "<unknown>", cluster_id)
    w.clusters.ensure_cluster_is_running(cluster_id)
    return "started (or confirmed already running)"


def restart_running_cluster(w: WorkspaceClient, cluster_id: str) -> str:
    """Restarts a running cluster after caller authorization is configured."""
    user_id = st.context.headers.get("X-Forwarded-User", "")
    if not user_id:
        raise PermissionError("Verified user identity is required")

    # TODO: Authorize cluster_id for user_id using the deployment's
    # server-side cluster ownership/administrator policy.
    raise PermissionError("Cluster restart authorization is not configured")


def deploy_notebook_template(w: WorkspaceClient, template_local_path: str,
                             target_folder: str, target_filename: str,
                             acting_user: str = "") -> tuple[str, bool]:
    """Deploys one bundled template notebook (a plain .ipynb file, tracked
    in this app's own Git repo alongside app.yaml, the JAR, etc.) to
    target_folder/target_filename in the Workspace.

    Never overwrites an existing file. If that exact path already exists,
    does nothing and returns (path, False). Returns (path, True) if newly
    written.

    template_local_path: a LOCAL filesystem path (the running app's own
    checked-out files, same as how install_jar reads the bundled JAR).
    """
    from databricks.sdk.service.workspace import ImportFormat

    if not target_folder.startswith("/Workspace/"):
        raise ValueError(
            f"target_folder must be a Workspace path starting with /Workspace/ "
            f"(got: {target_folder}). Notebooks cannot be stored under /Volumes/."
        )

    current_user_email = get_current_user_email()
    if not current_user_email:
        raise PermissionError("Missing verified user identity")

    user_workspace_root = f"/Workspace/Users/{current_user_email}"
    normalized_target = os.path.normpath(target_folder)
    if os.path.commonpath([user_workspace_root, normalized_target]) != user_workspace_root:
        raise ValueError(
            f"target_folder must be inside the current user's Workspace folder "
            f"({user_workspace_root})"
        )
    target_folder = normalized_target

    # Normalize to defeat traversal (e.g. /Workspace/Users/victim/..)
    norm_folder = posixpath.normpath(target_folder)
    if not norm_folder.startswith("/Workspace/"):
        raise ValueError("target_folder escapes /Workspace/ after normalization.")
    # Confine each user to their own home tree.
    if acting_user:
        user_root = f"/Workspace/Users/{acting_user}"
        if posixpath.commonpath([user_root, norm_folder]) != user_root:
            raise PermissionError(
                f"You may only deploy notebooks under your own folder ({user_root})."
            )
    _audit.info("action=deploy_notebook user=%s target=%s", acting_user or "<unknown>", norm_folder)
    target_path = f"{norm_folder.rstrip('/')}/{target_filename}"

    try:
        w.workspace.get_status(target_path)
        return target_path, False  # already exists, untouched
    except Exception:
        pass  # doesn't exist yet -- safe to write

    w.workspace.mkdirs(target_folder)

    with open(template_local_path, "rb") as f:
        content = f.read()

    try:
        w.workspace.upload(target_path, content, format=ImportFormat.JUPYTER, overwrite=False)
    except Exception as e:
        if "does not exist" in str(e):
            raise RuntimeError(
                f"Could not write to {target_folder}. This folder exists, "
                f"but the app's service principal likely lacks write "
                f"permission on it. Grant the app's service principal "
                f"'Can Manage' or 'Can Edit' permission on this Workspace "
                f"folder, then try again. Original error: {e}"
            ) from e
        raise

    return target_path, True


def deploy_notebook_set(w: WorkspaceClient, app_local_dir: str,
                        notebooks: list, target_folder: str) -> list:
    """Deploys a linked SET of modular notebooks into the SAME target_folder,
    preserving each one's original filename exactly.

    app_local_dir: the app's own local root directory (e.g.
    os.path.dirname(os.path.dirname(__file__)) from the calling page).
    """
    results = []
    for nb in notebooks:
        local_path = os.path.join(app_local_dir, nb["relative_path"])
        try:
            path, was_new = deploy_notebook_template(w, local_path, target_folder, nb["filename"])
            results.append({"display_name": nb["display_name"], "path": path, "was_new": was_new, "error": None})
        except Exception as e:
            results.append({"display_name": nb["display_name"], "path": None, "was_new": False, "error": str(e)})
    return results