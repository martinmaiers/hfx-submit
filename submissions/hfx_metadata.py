"""Build the HFX 0.2.0 document that is passed to validation.

`Submission.metadata` holds `title` and `description` (SIP side, not part of HFX) and `hfx`, the
fragments the wizard collected. `Submission.license` is the single source of the frequency data
license. `build_document` assembles them. It does not validate: HFX-tools does (ADR 0009), so a
missing field shows up as a validation finding.
"""

HFX_VERSION = "0.2.0"

# SPDX id -> (name, URL, policy note). Policy: SIP Open Science and Licensing Policy section 5.1
# (.github repo, policies/LICENSING.md). Which ids are offered is configuration
# (`settings.WIZARD_LICENSES`). Custom licenses need curator review and are not offered yet.
LICENSES = {
    "CC0-1.0": (
        "Creative Commons Zero 1.0 Universal",
        "https://creativecommons.org/publicdomain/zero/1.0/",
        "Strongly encouraged",
    ),
    "CC-BY-4.0": (
        "Creative Commons Attribution 4.0 International",
        "https://creativecommons.org/licenses/by/4.0/",
        "Preferred default",
    ),
    "CC-BY-SA-4.0": (
        "Creative Commons Attribution-ShareAlike 4.0 International",
        "https://creativecommons.org/licenses/by-sa/4.0/",
        "Accepted",
    ),
    "CC-BY-NC-4.0": (
        "Creative Commons Attribution-NonCommercial 4.0 International",
        "https://creativecommons.org/licenses/by-nc/4.0/",
        "Accepted. Limits commercial reuse. Not on the Open Definition list",
    ),
    "CC-BY-ND-4.0": (
        "Creative Commons Attribution-NoDerivatives 4.0 International",
        "https://creativecommons.org/licenses/by-nd/4.0/",
        "Discouraged but accepted. Limits sharing of adapted versions. "
        "Not on the Open Definition list",
    ),
    "CC-BY-NC-ND-4.0": (
        "Creative Commons Attribution-NonCommercial-NoDerivatives 4.0 International",
        "https://creativecommons.org/licenses/by-nc-nd/4.0/",
        "Discouraged but accepted. Limits commercial reuse and adapted versions. "
        "Not on the Open Definition list",
    ),
}


def license_object(spdx_id: str) -> dict:
    """HFX `license` object for a catalogue id. An unknown id keeps only the identifier."""
    if spdx_id not in LICENSES:
        return {"identifier": spdx_id}
    name, url, _ = LICENSES[spdx_id]
    return {"identifier": spdx_id, "name": name, "url": url}


def build_document(submission) -> dict:
    meta = {**(submission.metadata.get("hfx") or {})}
    if submission.data_reference:
        meta["frequencyLocation"] = submission.data_reference
    if submission.license:
        meta["license"] = license_object(submission.license)
    return {"version": HFX_VERSION, "metadata": meta}
