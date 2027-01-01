# Sourced by the build and release workflows. The privacy policy and Play's data-safety form rely on the built app
# having no code and no permissions; a dependency or AGP change could merge in a permission or drop hasCode="false"
# without touching AndroidManifest.xml (SEC-14).
# check_manifest_privacy <artifact name> <APK, or any zip with the binary AndroidManifest.xml at its root>
check_manifest_privacy() {
  local aapt2="$ANDROID_HOME/build-tools/37.0.0/aapt2" xmltree perms_dump has_code perms
  if ! xmltree=$("$aapt2" dump xmltree --file AndroidManifest.xml "$2"); then
    echo "::error::Could not read the $1's manifest with aapt2."; return 1
  fi
  if ! perms_dump=$("$aapt2" dump permissions "$2"); then
    echo "::error::Could not read the $1's manifest permissions with aapt2."; return 1
  fi
  has_code=$(printf '%s\n' "$xmltree" | sed -n 's/.*:hasCode(0x0101000c)=\([^ ]*\).*/\1/p')
  perms=$(printf '%s\n' "$perms_dump" | { grep -v '^package:' || true; } | paste -sd' ')
  if [ "$has_code" != false ]; then
    echo "::error::The $1's manifest has hasCode=\"$has_code\", expected \"false\"."; return 1
  fi
  if [ -n "$perms" ]; then
    echo "::error::The $1's manifest declares permissions: $perms"; return 1
  fi
}
