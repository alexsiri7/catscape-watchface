# Sourced by the CI build steps: retry "$@" up to 3 times, waiting 60 s then 120 s.
# services.gradle.org downloads time out now and then (#44).
retry() {
  for attempt in 1 2 3; do
    if "$@"; then return 0; fi
    if [ "$attempt" -lt 3 ]; then
      echo "::warning::$1 failed (attempt $attempt of 3), retrying in $((attempt * 60))s"
      sleep $((attempt * 60))
    fi
  done
  return 1
}
