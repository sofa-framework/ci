import checkPRInfoBeforeBuild as CP
import sys

if __name__ == "__main__":


    # Export PR information
    pr_data = CP.fetch_pr_data()

    # Export PR information (url, name, sha)
    pr_sha = CP.export_pr_sha(pr_data)

    # Check compilation options in PR body
    CP.check_body_for_tags(pr_data)

    # Extract dependency repositories
    dependency_dict, is_merged_dict = CP.extract_ci_depends_on(pr_data)

    # Publish ci depends on message and set action status
    status = CP.check_ci_depends_on(pr_data, pr_sha, dependency_dict=dependency_dict, is_merged_dict=is_merged_dict)

    if not(status):
        print("❌ ci-depends-on requirements have not been met.")
    sys.exit( not(status) )
