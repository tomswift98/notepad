#!/bin/sh
# Print VERSION=1.0 for the tag v1.0, or a test version when there is no tag.
set -eu

if [ "${GITHUB_REF_TYPE:-}" = tag ]; then
    version=${GITHUB_REF_NAME#v}
    if ! echo "$version" | grep -Eqx '[0-9]+(\.[0-9]+){1,2}'; then
        echo "The tag $GITHUB_REF_NAME does not look like v1.0 or v1.0.1" >&2
        exit 1
    fi
else
    version=0.0.${GITHUB_RUN_NUMBER:-0}
fi
echo "VERSION=$version"
