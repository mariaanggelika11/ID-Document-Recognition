from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2] / "profiles"


def load_profiles():
    profiles = []
    for path in sorted(ROOT.glob("*/*.yaml")):
        with path.open(encoding="utf-8") as handle:
            profile = yaml.safe_load(handle)
        if not isinstance(profile, dict) or not isinstance(profile.get("labels"), dict):
            raise ValueError("Invalid layout profile")
        profiles.append(profile)
    return profiles


def select_profile(jurisdiction, evidence, width, height):
    # Never select an unverified state layout on a state-name match alone.
    profiles = load_profiles()
    candidates = [p for p in profiles if p.get("jurisdiction") == jurisdiction.code and p.get("verified")]
    if candidates:
        # Explicit verified profiles must supply discriminative header markers before use.
        text = " ".join(e.text.upper() for e in evidence)
        for profile in candidates:
            markers = profile.get("required_markers", [])
            if markers and all(marker.upper() in text for marker in markers):
                return profile
    return next(p for p in profiles if p["id"] == "generic-front-v1")
