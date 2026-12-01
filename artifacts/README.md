# Artifacts

Versioned outputs computed from local data, **aggregates only** (never videos, keypoints or
per-athlete values):

- `elite_profile.json`: elite video profile (`sprintlab elite-profile`, ADR 0013), written once the
  local library has at least 5 usable athletes for a metric. Read by `analyze` and the API (also in
  the Docker image).
