# Sourced by the build and release workflows. The privacy policy and Play's data-safety form rely on the built app
# having no code and no permissions; a dependency or AGP change could merge in a permission or drop hasCode="false"
# without touching AndroidManifest.xml (SEC-14). Each workflow extracts the values from its own artifact.
# check_manifest_privacy <artifact name> <hasCode value> <declared permissions, space-separated>
check_manifest_privacy() {
  if [ "$2" != false ]; then
    echo "::error::The $1's manifest has hasCode=\"$2\", expected \"false\"."; return 1
  fi
  if [ -n "$3" ]; then
    echo "::error::The $1's manifest declares permissions: $3"; return 1
  fi
}
