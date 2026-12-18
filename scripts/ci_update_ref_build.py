#!python
"""Build-job steps of CI_generate_regression_references (run by CI_build_and_test / CI_macos_linux_windows_pixi).

  ci_update_ref_build.py prepare   delete the listed references, write the `--filter` regex to <BUILD_DIR>/ci_update_ref/filter.txt
  ci_update_ref_build.py commit    commit the new references of this OS in the Regression plugin, rebase, push (with retries)

Every reference lives in the Regression plugin ($REGRESSION_DIR): the regression files of SOFA and of the plugins
must declare a reference directory under `$REGRESSION_DIR`.

Environment: CI_UPDATE_REF (JSON of ci_update_ref_setup.py), SRC_DIR, BUILD_DIR, REGRESSION_DIR,
             BUILD_COMMIT (hash or HEAD). Git pushes with the credentials set up by the git-auth action of the job.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SRC_DIR = os.environ.get("SRC_DIR")
BUILD_DIR = os.environ.get("BUILD_DIR")
REGRESSION_DIR = os.environ.get("REGRESSION_DIR")

# Shared utilities of the Regression plugin (no SOFA import needed)
sys.path.insert(0, os.path.join(REGRESSION_DIR or "", "SofaRegressionProgram", "tools"))
import RegressionUtils  # noqa: E402
import RegressionHelper  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ci_update_ref_tools as tools  # noqa: E402  (shared retry loop with exponential sleep)

PUSH_RETRIES = 5


def os_name():
    """Reference folder of this build: forced by CI_UPDATE_REF_OS when the regression runs in a docker image."""
    return os.environ.get("CI_UPDATE_REF_OS") or RegressionHelper.get_os()


def load_payload():
    return json.loads(os.environ["CI_UPDATE_REF"])


def fetched_dir():
    return os.path.join(BUILD_DIR, "external_directories", "fetched")


def input_folders():
    return [os.path.join(SRC_DIR, "examples"), os.path.join(SRC_DIR, "applications"), fetched_dir()]


def plugin_folders():
    """Folders holding the plugins, in lookup order: in-tree plugins and projects, then the fetched externals."""
    return [os.path.join(SRC_DIR, "applications", "plugins"), os.path.join(SRC_DIR, "applications", "projects"),
            fetched_dir()]


def list_plugins(folder):
    """Plugin directories of `folder` (the `<name>-build` / `<name>-temp` folders of the fetched externals excluded)."""
    if not os.path.isdir(folder):
        return []
    return sorted(d for d in os.listdir(folder)
                  if os.path.isdir(os.path.join(folder, d)) and not d.endswith(("-build", "-temp")))


def find_plugin_dir(folder, key):
    """Directory of the plugin `key` in `folder`, or None.

    The key is a GitHub repository name, which is case-insensitive (SofaSPHFluid names the SofaSphFluid
    checkout): an exact match wins, else the case-insensitive one. The directory name actually present on
    disk is always returned: on Windows `os.path.isdir` accepts any casing, but the regression files are
    found by walking the file system, so a root spelled like the key would never match their paths.
    """
    names = list_plugins(folder)
    if key in names:
        return os.path.join(folder, key)
    for name in names:
        if name.lower() == key.lower():
            return os.path.join(folder, name)
    return None


def plugin_root(key):
    """Root directory of the repository `key` of the ci-update-ref format: `sofa` is the SOFA sources, any other
    key is the plugin checked out under applications/plugins, applications/projects or the fetched externals.

    Raises ValueError if no such plugin is checked out (the key is matched case-insensitively, see find_plugin_dir).
    """
    if key.lower() == "sofa":
        return SRC_DIR
    for folder in plugin_folders():
        found = find_plugin_dir(folder, key)
        if found is not None:
            return found
    available = sorted({name for folder in plugin_folders() for name in list_plugins(folder)})
    raise ValueError(f"Unknown repository '{key}' in ci-update-ref: no plugin directory of that name (case-insensitive) "
                     f"under {', '.join(plugin_folders())}. Checked-out plugins: {', '.join(available) or 'none'}")


def is_inside(path, root):
    return RegressionUtils.is_under(os.path.abspath(path), os.path.abspath(root))


def reference_folders(scenes):
    """Reference folders `<ref_dir>/<os>` (absolute) of the listed scenes, with the scene value of each entry.

    Returns {folder: [scene_value, ...]}. Raises ValueError if a scene is unknown or if its regression file
    declares a reference directory outside of the Regression plugin.
    """
    current_os = os_name()
    folders = {}
    for key, scene_list in scenes.items():
        root = plugin_root(key)
        for scene in scene_list:
            entries = RegressionUtils.find_scene_entries(input_folders(), os.path.join(root, scene))
            if not entries:
                raise ValueError(f"Scene '{scene}' of '{key}' is not listed in any regression file")
            for regression_file, value, ref_dir in entries:
                if not is_inside(ref_dir, REGRESSION_DIR):
                    raise ValueError(f"{regression_file} declares the reference directory {ref_dir}, outside of the "
                                     f"Regression plugin ({REGRESSION_DIR}): every reference must be under $REGRESSION_DIR")
                folders.setdefault(os.path.abspath(os.path.join(ref_dir, current_os)), []).append(value)
    return folders


def prepare():
    payload = load_payload()
    regex = None
    if payload["regression"]["skipped"]:
        print("Nothing to generate: the Regression branch could not be created.")
    else:
        scenes = payload["scenes"]
        roots = {k: plugin_root(k) for k in scenes}
        regex = RegressionUtils.build_filter_from_update_ref(scenes, roots, input_folders())
        for folder, values in reference_folders(scenes).items():
            for value in values:
                prefix = RegressionUtils.reference_file_path(os.path.dirname(folder), os.path.basename(folder), value)
                for ref_file in RegressionUtils.list_reference_files(prefix):
                    print(f"Deleting {ref_file}")
                    os.remove(ref_file)

    out = Path(BUILD_DIR) / "ci_update_ref"
    out.mkdir(parents=True, exist_ok=True)
    (out / "filter.txt").write_text(regex or "", encoding="utf-8")
    print(f"Filter regex: {regex}")


# ======================================================================================================================


def git(*args, check=True, capture=False):
    return subprocess.run(["git", *args], cwd=REGRESSION_DIR, check=check, text=True,
                          stdout=subprocess.PIPE if capture else None)


def changed_files(pathspecs):
    """(modified_or_added, deleted) paths of the references, relative to the repository root."""
    out = git("status", "--porcelain", "-z", "--untracked-files=all", "--", *pathspecs, capture=True).stdout
    entries = [e for e in out.split("\0") if e]
    present, deleted = [], []
    for e in entries:
        status, path = e[:2], e[3:]
        (deleted if "D" in status else present).append(path)
    return present, deleted


def build_commit_hash():
    commit = os.environ.get("BUILD_COMMIT", "HEAD")
    if commit in ("", "HEAD"):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=SRC_DIR, check=True, text=True,
                                stdout=subprocess.PIPE).stdout.strip()
    return commit


def commit():
    payload = load_payload()
    repo, branch = payload["regression"], payload["branch"]
    if repo["skipped"]:
        print("Nothing to commit: the Regression branch could not be created.")
        return
    # The OS name is the reference folder name, e.g. ubuntu / fedora / macos / windows
    message = f"{os_name()} references from {payload['pr_repo']}#{payload['pr_number']} commit {build_commit_hash()}"

    top = git("rev-parse", "--show-toplevel", capture=True).stdout.strip()
    pathspecs = sorted({os.path.relpath(folder, top).replace(os.sep, "/") for folder in reference_folders(payload["scenes"])})
    present, deleted = changed_files(pathspecs)
    if not present and not deleted:
        print("No reference changed, nothing to commit.")
        return

    # Keep the generated files aside: the Regression checkout is not on the references branch (nor may contain it)
    with tempfile.TemporaryDirectory() as tmp:
        for path in present:
            dest = Path(tmp) / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(os.path.join(top, path), dest)

        git("fetch", repo["url"], f"+refs/heads/{branch}:refs/remotes/ci-update-ref/{branch}")
        git("checkout", "-f", "-B", branch, f"refs/remotes/ci-update-ref/{branch}")

        for path in present:
            target = os.path.join(top, path)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(Path(tmp) / path, target)
        for path in deleted:
            if os.path.exists(os.path.join(top, path)):
                os.remove(os.path.join(top, path))

    git("add", "-A", "--", *pathspecs)
    if git("diff", "--cached", "--quiet", check=False).returncode == 0:
        print("References identical to the branch content, nothing to commit.")
        return
    git("commit", "-m", message)

    def rebase_and_push():
        git("pull", "--rebase", repo["url"], branch)
        return git("push", repo["url"], f"HEAD:refs/heads/{branch}", check=False).returncode

    # Concurrent jobs push on the same branch: a rejected push is retried after a rebase, with exponential sleep
    if tools.retry(rebase_and_push, retries=PUSH_RETRIES, retry_on=lambda rc: rc != 0, what="git push") != 0:
        sys.exit(1)
    print(f"References pushed on {repo['full_name']}:{branch}")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("prepare", "commit"):
        print(__doc__)
        sys.exit(1)
    {"prepare": prepare, "commit": commit}[sys.argv[1]]()
