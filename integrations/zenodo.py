"""Zenodo adapter for guided archival (issue #34, ADR 0009).

A sibling of `integrations/hfx_tools.py`, kept apart so that file stays untouched. It uses only
`hfx_tools.api` (`ZenodoRelease`). The token is passed in as an argument and never stored here.
Tests inject `opener`, so they never reach Zenodo.
"""

from collections.abc import Callable
from pathlib import Path

from hfx_tools import api

ZenodoError = api.ZenodoError
ConfigError = api.ConfigError


def release_spec(submission, creator: dict, file_names: list[str]) -> dict:
    """A `zenodo-release` dict for one submission. Metadata comes from the reviewed submission."""
    meta = submission.metadata
    return {
        "release_id": f"hfx-submit-{submission.pk}",
        "metadata": {
            "upload_type": "dataset",
            "title": meta.get("title", ""),
            "description": meta.get("description", ""),
            "version": str(meta.get("version") or "1"),
            # Zenodo license ids are lower-case SPDX ids.
            "license": submission.license.lower(),
            "access_right": "open",
            "creators": [creator],
        },
        "files": file_names,
    }


def new_release(
    spec: dict,
    files_dir: Path,
    *,
    target: str,
    token: str,
    state: dict,
    on_state_change: Callable[[dict], None],
    opener=None,
) -> "api.ZenodoRelease":
    return api.ZenodoRelease(
        spec,
        files_dir,
        target=target,
        token=token,
        state=state,
        on_state_change=on_state_change,
        opener=opener,
    )
