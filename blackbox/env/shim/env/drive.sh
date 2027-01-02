#!/usr/bin/env bash
# The baseline-09 orchestration calls $V0_HARNESS/env/drive.sh; in the black-box run that is the launch-profile driver.
exec bash "$(dirname "${BASH_SOURCE[0]}")/../../drive.sh" "$@"
