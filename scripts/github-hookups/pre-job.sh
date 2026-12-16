#!/bin/bash

#Create folder for this run
REF_TYPE=$(echo $GITHUB_REF | awk -F '/' '{print $2}')
BRANCH_OR_PR_NUMBER=$(echo $GITHUB_REF | awk -F '/' '{print $3}')

if [ "$REF_TYPE" = "pull" ]; then
    echo "Setting env for PR #$BRANCH_OR_PR_NUMBER"
    WORK_FOLDER=$GITHUB_WORKSPACE/PR$BRANCH_OR_PR_NUMBER
elif [[ "$GITHUB_WORKFLOW" == *regression* ]]; then
    echo "Setting env for regression references generation"
    cat "$GITHUB_EVENT_PATH"
    if cat "$GITHUB_EVENT_PATH" | grep -q "ci-update-ref"; then
        REPOSITORY_NAME=$(jq -r '.inputs.["ci-update-ref"] | fromjson | .pr_repo' "$GITHUB_EVENT_PATH")
        BRANCH_OR_PR_NUMBER=$(jq -r '.inputs.["ci-update-ref"] | fromjson | .pr_number' "$GITHUB_EVENT_PATH")
        WORK_FOLDER=$GITHUB_WORKSPACE/RegGen/${REPOSITORY_NAME}/PR${BRANCH_OR_PR_NUMBER}
    else
        WORK_FOLDER=$GITHUB_WORKSPACE/RegGen/${GITHUB_RUN_ID}/ATT${GITHUB_RUN_ATTEMPT}
    fi
else
    if [ "$GITHUB_REPOSITORY_OWNER" != "sofa-framework" ]; then
        echo "This commit doesn't belong to the sofa-framework repository, exiting the job"
        exit 1
    else
        echo "Setting env for commit $(cut -c -8 <<< "$GITHUB_SHA")"
        WORK_FOLDER=$GITHUB_WORKSPACE/$BRANCH_OR_PR_NUMBER/$(cut -c -8 <<< "$GITHUB_SHA")
    fi
fi


if [ ! -d  $WORK_FOLDER ]; then
  mkdir -p $WORK_FOLDER
fi

echo "Work folder set to $WORK_FOLDER"


if [ "$RUNNER_OS" = "Windows" ]; then
	WORK_FOLDER=/c/sl-gha

    echo  "Cleaning old symlink"
    cmd //c "rmdir C:\sl-gha" > /dev/null || true

	#Use symbolic link to reduce path length
	cmd //c "mklink /D C:\sl-gha\ ${WORK_FOLDER//\//\\}" > /dev/null
	echo "Using simlink '$WORK_FOLDER' to reduce path length problem on Windows"
fi

if [[ -z "$DOCKERHUB_TOKEN" && "$RUNNER_OS" == "Linux" ]]; then
    echo "The environement variable DOCKERHUB_TOKEN should be defined as a read token for docker hub"
    exit 1
elif [[ "$RUNNER_OS" == "Linux" ]]; then
    echo "::add-mask::$DOCKERHUB_TOKEN"
fi

#Hide the Github token if it exists in the env
if [[ -n "$GH_TOKEN" ]]; then
    echo "::add-mask::$GH_TOKEN"
fi


echo "Current environement is:"
env

echo "Python3 env details"
python3 --version
python3 -m pip list
python3 -m site


echo $WORK_FOLDER>$GITHUB_WORKSPACE/$GITHUB_WORKFLOW_SHA

exit 0
