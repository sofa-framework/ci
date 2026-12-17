#!python
"""Setup job of CI_generate_regression_references.

Parses the INPUT-PR description (tags, `[ci-update-ref {json}]`), resolves the Regression repository and the start
point of the references branch (every reference lives in the Regression plugin), creates that branch and exports
the build inputs.

The INPUT-PR (environment PR_URL, e.g. https://github.com/sofa-framework/SofaPython3/pull/12) is either:
- a PR on sofa-framework/sofa: it is built as the regular CI does (SOFA-PR case);
- a PR on any other repository: sofa `master` (HEAD) is built and the INPUT-PR is added to the `ci-depends-on`
  structure, so that the build checks it out instead of the default branch of its repository.
In both cases the `[ci-depends-on ...]` tags of the INPUT-PR description are honored.

The references are pushed on the branch BRANCH of the Regression repository (never on a DEP-PR branch itself), with
one exception: when the Regression DEP-PR is the REF-PR of this very INPUT-PR (its head is BRANCH, as the summary
comment of a previous run asked the user to add it), the references are pushed into that REF-PR, which is updated.

Environment: GITHUB_TOKEN (the bot token), PR_URL, GITHUB_ENV.
Terminology: INPUT-PR, DEP-PR (ci-depends-on) and REF-PR (see the finish script).
"""
import json
import os
import re
import sys

import requests

SOFA_REPO = "sofa-framework/sofa"
DEFAULT_ORG = "sofa-framework"
REGRESSION_REPO = "Regression"  # the only repository receiving references
SH_BUILDERS = ["sh-ubuntu_gcc_release", "sh-fedora_clang_release", "sh-macos_clang_release"]
PIXI_BUILDERS = ["windows-latest"]  # the pixi workflow only runs the regression on Windows


def parse_pr_url(url):
    """'https://github.com/owner/repo/pull/N' -> ('owner/repo', 'N')."""
    match = re.fullmatch(r"https://github\.com/([^/\s]+/[^/\s]+)/pull/(\d+)/?", (url or "").strip())
    if match is None:
        raise ValueError(f"PR_URL must look like https://github.com/owner/repo/pull/N, got: {url!r}")
    return match.group(1), match.group(2)


# checkPRInfoBeforeBuild.py reads its configuration (GITHUB_TOKEN, PR_NUMBER) at import time
if not os.environ.get("GITHUB_TOKEN") or not os.environ.get("PR_URL"):
    print("Error: GITHUB_TOKEN and PR_URL are required.")
    sys.exit(1)
PR_REPO, PR_NUMBER = parse_pr_url(os.environ["PR_URL"])
os.environ["PR_NUMBER"] = PR_NUMBER

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checkPRInfoBeforeBuild as pr_info  # noqa: E402  (reused: PR fetch, tags and ci-depends-on parsing)
import ci_update_ref_tools as tools  # noqa: E402  (every REST request is retried on 5xx, see request())

pr_info.API_URL = f"https://api.github.com/repos/{PR_REPO}"  # the INPUT-PR may not be on sofa-framework/sofa
BRANCH = f"ci/add_{PR_REPO.split('/')[1]}_pr{PR_NUMBER}_references"


def parse_ci_update_ref(body):
    """Return the `[ci-update-ref {json}]` structure of a PR description ({} if absent)."""
    match = re.search(r"\[ci-update-ref\s+(?=\{)", body or "")
    if match is None:
        return {}
    data, end = json.JSONDecoder().raw_decode(body, match.end())
    if not body[end:].lstrip().startswith("]"):
        raise ValueError("Malformed [ci-update-ref ...] tag: missing closing bracket")
    if not isinstance(data, dict) or not all(
            isinstance(k, str) and isinstance(v, list) and all(isinstance(s, str) for s in v)
            for k, v in data.items()):
        raise ValueError('ci-update-ref must be {"sofa": ["scene.scn"], "plugin_name": [...]}')
    return {k: v for k, v in data.items() if v}


def api(method, path, **kwargs):
    """GitHub REST request with retries on 5xx (ci_update_ref_tools.request)."""
    return tools.api(method, path, pr_info.HEADERS, **kwargs)


def split_repo_url(url):
    """'https://github.com/org/name(.git)' -> 'org/name'."""
    return "/".join(url.rstrip("/").removesuffix(".git").split("/")[-2:])


def branch_head_sha(full_name, branch):
    r = api("GET", f"repos/{full_name}/git/ref/heads/{branch}")
    r.raise_for_status()
    return r.json()["object"]["sha"]


def create_branch(full_name, sha):
    """Create BRANCH at `sha`. Returns None on success (or if it already exists), else the failure reason."""
    r = api("POST", f"repos/{full_name}/git/refs", json={"ref": f"refs/heads/{BRANCH}", "sha": sha})
    if r.status_code == 201:
        print(f"Branch {BRANCH} created on {full_name} at {sha}")
        return None
    if r.status_code == 422 and "already exists" in r.text:
        print(f"Branch {BRANCH} already exists on {full_name}: it is reused")
        return None
    return f"{r.status_code} {r.json().get('message', '') if r.headers.get('content-type', '').startswith('application/json') else ''}".strip()


def default_branch(full_name):
    r = api("GET", f"repos/{full_name}")
    r.raise_for_status()
    return r.json()["default_branch"]


def add_input_pr_to_depends_on(pr_data, dep, is_merged):
    """A plugin INPUT-PR is checked out by the build like a DEP-PR (same structure as extract_ci_depends_on)."""
    key = pr_data["base"]["repo"]["name"]
    if key in dep:
        print(f"Warning: the INPUT-PR description has a [ci-depends-on] on its own repository {key}: it is ignored")
    dep[key] = {"repo_url": pr_data["head"]["repo"]["html_url"], "branch_name": pr_data["head"]["ref"],
                "pr_url": os.environ["PR_URL"].strip().rstrip("/")}
    is_merged[key] = pr_data["state"] == "closed"


def pr_base_branch(pr_url):
    """Base branch name of a PR given by its URL."""
    full_name, number = parse_pr_url(pr_url)
    r = api("GET", f"repos/{full_name}/pulls/{number}")
    r.raise_for_status()
    return r.json()["base"]["ref"]


def plan_regression_repo(dep, is_merged):
    """Repository and start point of the references branch.

    - open DEP-PR on Regression whose head is BRANCH, i.e. the REF-PR opened by a previous run for this INPUT-PR:
      head repository of that PR, its base branch as start point, `ref_pr_url` set (the REF-PR is updated in place);
    - other open DEP-PR on Regression (the INPUT-PR itself when it is on Regression): head repository and branch
      of that PR, `dep_pr_url` set (a REF-PR is opened on that branch);
    - otherwise: sofa-framework/Regression, default branch.
    """
    if REGRESSION_REPO in dep and not is_merged[REGRESSION_REPO]:
        full = split_repo_url(dep[REGRESSION_REPO]["repo_url"])  # head repo of the DEP-PR
        if dep[REGRESSION_REPO]["branch_name"] == BRANCH:
            return {"url": f"https://github.com/{full}.git", "full_name": full,
                    "base_branch": pr_base_branch(dep[REGRESSION_REPO]["pr_url"]), "dep_pr_url": None,
                    "ref_pr_url": dep[REGRESSION_REPO]["pr_url"]}
        return {"url": f"https://github.com/{full}.git", "full_name": full,
                "base_branch": dep[REGRESSION_REPO]["branch_name"], "dep_pr_url": dep[REGRESSION_REPO]["pr_url"],
                "ref_pr_url": None}
    full = f"{DEFAULT_ORG}/{REGRESSION_REPO}"
    return {"url": f"https://github.com/{full}.git", "full_name": full, "base_branch": default_branch(full),
            "dep_pr_url": None, "ref_pr_url": None}


def main():
    pr_data = pr_info.fetch_pr_data()
    update_ref = parse_ci_update_ref(pr_data.get("body"))
    if not update_ref:
        print("Error: no [ci-update-ref {json}] tag found in the INPUT-PR description.")
        sys.exit(1)

    pr_info.check_body_for_tags(pr_data)
    dep, is_merged = pr_info.extract_ci_depends_on(pr_data)
    forced_builders = pr_info.extract_ci_force_builder(pr_data)

    is_sofa_pr = PR_REPO.lower() == SOFA_REPO
    if is_sofa_pr:
        pr_info.export_pr_sha(pr_data)  # PR_OWNER_URL, PR_BRANCH_NAME, PR_COMMIT_SHA in GITHUB_ENV
        sofa_branch = pr_data["base"]["ref"]
    else:
        print(f"INPUT-PR on {PR_REPO}: building sofa master with the INPUT-PR as a ci-depends-on")
        add_input_pr_to_depends_on(pr_data, dep, is_merged)
        sofa_branch = "master"

    # ---- create the branch on the Regression repository (never push to a DEP-PR branch itself, except when the
    # DEP-PR is the REF-PR of this INPUT-PR: its head is the branch, the references are pushed into it)
    repo = plan_regression_repo(dep, is_merged)
    try:
        if repo["ref_pr_url"]:
            print(f"Branch {BRANCH} of {repo['full_name']} is the head of the REF-PR {repo['ref_pr_url']}: "
                  f"the references are pushed into it")
            repo["skipped"] = None
        else:
            repo["skipped"] = create_branch(repo["full_name"], branch_head_sha(repo["full_name"], repo["base_branch"]))
    except requests.HTTPError as e:
        repo["skipped"] = str(e)
    if repo["skipped"] is not None:
        print(f"Repository {repo['full_name']} skipped: {repo['skipped']}. No build will run.")

    payload = {"pr_url": os.environ["PR_URL"].strip().rstrip("/"), "pr_repo": PR_REPO, "pr_number": PR_NUMBER,
               "branch": BRANCH, "scenes": update_ref, "regression": repo}

    # ---- builders (same names as checkPRInfoBeforeBuild.py); none when the branch could not be created
    if repo["skipped"] is not None:
        pixi, sh = [], []
    elif forced_builders:
        pixi = [b for b in forced_builders if b in ["ubuntu-latest", "macos-latest", "macos-15-intel", "windows-latest"]]
        sh = [b for b in forced_builders if b not in pixi]
    else:
        pixi, sh = PIXI_BUILDERS, SH_BUILDERS

    with open(os.environ["GITHUB_ENV"], "a") as env_file:
        if not is_sofa_pr:
            env_file.write("PR_OWNER_URL=\nPR_BRANCH_NAME=\nPR_COMMIT_SHA=\n")
        env_file.write(f"SOFA_BRANCH_NAME={sofa_branch}\n")
        env_file.write(f"WITH_ALL_TESTS=False\n")
        env_file.write(f"FORCE_FULL_BUILD={pr_info.force_full_build_found}\n")
        env_file.write("CI_DEPENDS_ON=" + f"{dep}".replace("'", "\\\"") + "\n")
        env_file.write(f"CI_UPDATE_REF={json.dumps(payload, separators=(',', ':'))}\n")
        env_file.write(f"SH_BUILDER_OS={json.dumps(sh, separators=(',', ':'))}\n")
        env_file.write(f"PIXI_BUILDER_OS={json.dumps(pixi, separators=(',', ':'))}\n")


if __name__ == "__main__":
    main()
