from dataclasses import dataclass, field

from cets_empiar.cets_ro_crate_modification.cets_images import CetsImage


# A specimen track has to contain at least one image of these types.
TRACK_START_TYPES = ("frames", "tilt_series", "tomogram")

PLACEHOLDER_BIOSAMPLE = "TODO biosample"
PLACEHOLDER_PREPARATION = "TODO specimen preparation"


@dataclass
class SpecimenTrackPlan:
    files: dict[str, list[str]] = field(default_factory=dict)
    """Specimen id (the CETS region id) -> the files of its track."""
    unlinked: dict[str, str] = field(default_factory=dict)
    """File path -> why it is not linked to a source."""


def _plan_region(
    files: dict[str, CetsImage],
) -> dict[str, str]:
    """Return the files of one region that cannot be part of its track, with reasons."""

    def of_type(image_type: str) -> list[CetsImage]:
        return [image for image in files.values() if image.image_type == image_type]

    tomograms = of_type("tomogram")
    tilt_series = of_type("tilt_series")

    # The tomogram a segmentation was made from, if there is one, otherwise the first.
    segmented = {source for image in of_type("segmentation") for source in image.source_ids}
    tomogram = next(
        (t for t in tomograms if t.cets_id in segmented),
        tomograms[0] if tomograms else None,
    )

    if tomogram and tomogram.source_ids:
        series = next((s for s in tilt_series if s.cets_id in tomogram.source_ids), None)
    else:
        series = tilt_series[0] if tilt_series else None
    if series:
        used_stacks = set(series.source_ids)
    else:
        # A tilt series without a file leaves its frames as the tomogram's source.
        used_stacks = set(tomogram.source_stack_ids) if tomogram else set()

    unlinked = {}
    for path, image in files.items():
        if image.image_type == "frames" and used_stacks and image.cets_id not in used_stacks:
            unlinked[path] = "frames not used by the tilt series in the specimen track"
        elif image.image_type == "tilt_series" and image is not series:
            unlinked[path] = "not the tilt series in the specimen track"
        elif image.image_type == "tomogram" and image is not tomogram:
            unlinked[path] = "not the tomogram in the specimen track"
        elif image.image_type == "segmentation":
            # With no source named, a region's only tomogram is the only candidate.
            from_track_tomogram = tomogram is not None and (
                tomogram.cets_id in image.source_ids
                or (not image.source_ids and len(tomograms) == 1)
            )
            if not from_track_tomogram:
                unlinked[path] = "its source tomogram is not in the specimen track"

    return unlinked


def plan_specimen_tracks(images: dict[str, CetsImage]) -> SpecimenTrackPlan:
    """
    Plan one specimen track for each CETS region.

    ro-crate-ingest does not take source images as input. It infers them within
    a track from the order of the stages (frames, tilt series, tomogram,
    segmentation), linking one tilt series and one tomogram per specimen. An
    image whose inferred link would not match CETS is written as a plain image
    instead, so that no link is claimed which CETS does not support.

    Args:
        images: Crate file path -> the CETS image it is (part of), for every
            file being assigned.
    """

    regions: dict[str, dict[str, CetsImage]] = {}
    for path, image in images.items():
        if image.region_id:
            regions.setdefault(image.region_id, {})[path] = image

    plan = SpecimenTrackPlan()
    for region_id, files in regions.items():
        unlinked = _plan_region(files)
        plan.unlinked.update(unlinked)

        # ro-crate-ingest fails on a specimen with nothing but plain images.
        if any(
            image.image_type in TRACK_START_TYPES and path not in unlinked
            for path, image in files.items()
        ):
            plan.files[region_id] = list(files)

    return plan


def placeholder_specimen_metadata() -> dict:
    """
    The biosample and specimen preparation that specimen tracks require. CETS
    does not describe either, so they are left for a curator to fill in.
    """

    return {
        "rembis": {
            "biosamples": [{
                "title": PLACEHOLDER_BIOSAMPLE,
                "biological_entity_description": "TODO",
                "organism_classification": [{"common_name": "TODO", "scientific_name": "TODO"}],
            }],
            "specimen_imaging_preparation_protocols": [{
                "title": PLACEHOLDER_PREPARATION,
                "protocol_description": "TODO",
            }],
        },
        "specimen_defaults": {
            "biosample_title": PLACEHOLDER_BIOSAMPLE,
            "specimen_imaging_preparation_protocol_titles": [PLACEHOLDER_PREPARATION],
        },
    }
