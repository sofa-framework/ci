import checkPRInfoBeforeBuild as CP


if __name__ == "__main__":


    # Export PR information
    pr_data = CP.fetch_pr_data()

    # check_if_draft(pr_data)    # Uncomment to de-activate CI on draft PR
    # if is_draft_pr :           # ---
    #                            # Give insight here ..
    #    exit(0)                 # ---

    # Export PR information (url, name, sha)
    pr_sha = CP.export_pr_sha(pr_data)

    # Check compilation options in PR body
    CP.check_body_for_tags(pr_data)

    # Extract dependency repositories
    dependency_dict, is_merged_dict = CP.extract_ci_depends_on(pr_data)

    # Publish ci depends on message and set action status
    CP.check_ci_depends_on(pr_data, pr_sha, dependency_dict=dependency_dict, is_merged_dict=is_merged_dict)
