import cets_data_model.models.models as cets_models
import glob
import json
import logging
import re
import yaml
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from cets_empiar.cets_utils import dict_to_cets_model
from cets_empiar.cets_ro_crate_modification.cets_images import CetsImage, FileNote, find_cets_images
from cets_empiar.minimal_crate import (
    DEFAULT_DATASET_ID,
    MinimalCrate,
    read_minimal_crate,
)
from cets_empiar.cets_ro_crate_modification.specimen_tracks import (
    SpecimenTrackPlan,
    placeholder_specimen_metadata,
    plan_specimen_tracks,
)
from cets_empiar.settings import get_settings


logger = logging.getLogger(__name__)

# The order in which image types are written, following processing order.
IMAGE_TYPE_ORDER = ("frames", "tilt_series", "tomogram", "segmentation", "image")

EMPIAR_FILE_URL = re.compile(
    r"^(?:https?|ftp)://ftp\.ebi\.ac\.uk/empiar/world_availability/(\d+)/(.+)$"
)


def crate_file_path(cets_path: str, accession_id: str | None) -> str:
    """Convert a file location in CETS to the form used in the crate's file list."""

    match = EMPIAR_FILE_URL.match(cets_path)
    if not match:
        return cets_path.removeprefix("./")

    entry_number, path = match.groups()
    if accession_id and accession_id != f"EMPIAR-{entry_number}":
        raise ValueError(
            f"The CETS dataset refers to EMPIAR-{entry_number}, "
            f"but the RO-Crate is for {accession_id}."
        )
    return path


@dataclass(frozen=True)
class PlacedImage:
    """A file being assigned: the image it is (part of), and its crate dataset."""

    image: CetsImage
    dataset_id: str
    moved_from_default: bool = False


@dataclass
class DatasetImages:
    """The images to be written for one dataset."""

    moved_from_default: list[str] = field(default_factory=list)
    paths: dict[str, list[str]] = field(default_factory=dict)
    """Image type -> single-file images."""
    groups: dict[str, dict[str, list[str]]] = field(default_factory=dict)
    """Image type -> label -> files grouped under that label."""


def _dataset_of_source(image: CetsImage, crate: MinimalCrate) -> str | None:

    if not image.source_tomogram_path:
        return None
    source = crate_file_path(image.source_tomogram_path, crate.accession_id)
    dataset_id = crate.dataset_of_file.get(source)
    return None if dataset_id == DEFAULT_DATASET_ID else dataset_id


def assign_images_to_datasets(
    images: list[CetsImage],
    crate: MinimalCrate,
) -> tuple[dict[str, PlacedImage], list[FileNote]]:
    """
    Find the crate dataset for each image file.

    Curated crates keep no images in the Default dataset, so a file held there
    is moved to its source tomogram's dataset, or left out if there is no source.

    Returns:
        Crate file path -> placed image, and the files that could not be placed.
    """

    placed: dict[str, PlacedImage] = {}
    left_out: list[FileNote] = []

    for image in images:
        for cets_path in image.paths:
            path = crate_file_path(cets_path, crate.accession_id)

            if path in placed:
                if placed[path].image.image_type != image.image_type:
                    logger.warning(
                        f"{path} is listed as both {placed[path].image.image_type} and "
                        f"{image.image_type}; keeping {placed[path].image.image_type}."
                    )
                continue

            dataset_id = crate.dataset_of_file.get(path)
            if dataset_id is None:
                left_out.append(FileNote(path, "not in the crate's file list"))
                continue

            moved = dataset_id == DEFAULT_DATASET_ID
            if moved:
                dataset_id = _dataset_of_source(image, crate)
                if dataset_id is None:
                    left_out.append(
                        FileNote(path, f"{image.image_type} in the Default dataset, with no source to place it by")
                    )
                    continue

            if dataset_id not in crate.dataset_names:
                left_out.append(FileNote(path, "the file list gives it no known dataset"))
                continue

            placed[path] = PlacedImage(image, dataset_id, moved)

    return placed, left_out


def _final_type(path: str, item: PlacedImage, plan: SpecimenTrackPlan) -> str:

    return "image" if path in plan.unlinked else item.image.image_type


def group_by_dataset(
    placed: dict[str, PlacedImage],
    plan: SpecimenTrackPlan,
) -> dict[str, DatasetImages]:

    datasets: dict[str, DatasetImages] = {}
    plain_labels: dict[tuple, str] = {}

    for path, item in placed.items():
        image = item.image
        image_type = _final_type(path, item, plan)
        entry = datasets.setdefault(item.dataset_id, DatasetImages())

        if item.moved_from_default:
            entry.moved_from_default.append(path)

        if len(image.paths) == 1:
            entry.paths.setdefault(image_type, []).append(path)
            continue

        if image_type == "image":
            # Outside a specimen track the label is used as written, so must be unique.
            key = (image.region_id, image.cets_id)
            if key not in plain_labels:
                taken = image.cets_id in plain_labels.values()
                plain_labels[key] = f"{image.region_id} {image.cets_id}" if taken else image.cets_id
            label = plain_labels[key]
        else:
            # ro-crate-ingest prefixes the specimen, giving e.g. "Specimen_X tilt_series".
            label = image_type
        entry.groups.setdefault(image_type, {}).setdefault(label, []).append(path)

    return datasets


def _in_processing_order(datasets: dict[str, DatasetImages], crate: MinimalCrate) -> list[str]:
    """Dataset ids, ordered by the earliest processing stage each one holds."""

    def sort_key(dataset_id: str) -> tuple[int, str]:
        entry = datasets[dataset_id]
        first_stage = min(IMAGE_TYPE_ORDER.index(t) for t in entry.paths.keys() | entry.groups.keys())
        return first_stage, crate.dataset_names[dataset_id] or dataset_id

    return sorted(datasets, key=sort_key)


def build_modification_config(
    datasets: dict[str, DatasetImages],
    crate: MinimalCrate,
    plan: SpecimenTrackPlan,
) -> dict:

    config = {}
    if plan.files:
        config.update(placeholder_specimen_metadata())
        # The aliases are glob patterns, so paths have to be escaped.
        config["specimen_tracks"] = {
            "literal_alias_mappings": {
                specimen_id: [glob.escape(path) for path in paths]
                for specimen_id, paths in plan.files.items()
            }
        }

    name_counts = Counter(crate.dataset_names.values())
    dataset_blocks = []

    for dataset_id in _in_processing_order(datasets, crate):
        entry = datasets[dataset_id]
        name = crate.dataset_names[dataset_id]

        # Names are easier to read, but must identify one dataset.
        block = {"name": name} if name and name_counts[name] == 1 else {"id": dataset_id}

        if entry.moved_from_default:
            block["additional_files"] = {
                "patterns": [glob.escape(path) for path in entry.moved_from_default]
            }

        by_type = {}
        for image_type in IMAGE_TYPE_ORDER:
            selector = {}
            if image_type in entry.paths:
                selector["paths"] = entry.paths[image_type]
            if image_type in entry.groups:
                selector["groups"] = [
                    {"label": label, "paths": paths}
                    for label, paths in entry.groups[image_type].items()
                ]
            if selector:
                by_type[image_type] = selector

        block["images"] = {"by_type": by_type}
        dataset_blocks.append(block)

    config["datasets"] = dataset_blocks
    return config


def write_modification_config(
    config: dict,
    unlinked: list[FileNote],
    left_out: list[FileNote],
    output_path: Path,
    cets_file_name: str,
    accession_id: str | None,
) -> None:
    """Write the config, recording at its head what a curator needs to look at."""

    header = [
        f"# Generated by cets-empiar from {cets_file_name}"
        f" for {accession_id or 'a minimal RO-Crate'}."
    ]
    if "specimen_tracks" in config:
        header += [
            "#",
            "# Before applying: replace each TODO under 'rembis', and use the same titles",
            "# under 'specimen_defaults'.",
        ]
    for title, notes in (("Images without a source link", unlinked), ("Not assigned", left_out)):
        if notes:
            header += ["#", f"# {title} ({len(notes)}):"]
            header += [f"#   {note.path}  ({note.reason})" for note in notes]

    body = yaml.safe_dump(config, sort_keys=False, allow_unicode=True, width=4096)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(header) + "\n\n" + body, encoding="utf-8")


def _log_summary(
    placed: dict[str, PlacedImage],
    plan: SpecimenTrackPlan,
    datasets: dict[str, DatasetImages],
    crate: MinimalCrate,
) -> None:

    images: dict[str, dict[str, set]] = {}
    for path, item in placed.items():
        by_type = images.setdefault(item.dataset_id, {})
        by_type.setdefault(_final_type(path, item, plan), set()).add(item.image.paths)

    for dataset_id in _in_processing_order(datasets, crate):
        summary = ", ".join(
            f"{len(images[dataset_id][t])} {t}" for t in IMAGE_TYPE_ORDER if t in images[dataset_id]
        )
        logger.info(f"{crate.dataset_names[dataset_id]}: {summary}")

        moved = len(datasets[dataset_id].moved_from_default)
        if moved:
            logger.info(f"  {moved} file(s) moved here from the Default dataset")

    logger.info(f"{len(plan.files)} specimen track(s)")


def generate_modification_config(
    cets_path: Path,
    crate_path: Path,
    output_path: Path | None = None,
) -> Path:
    """
    Generate a modification config from a CETS dataset,
    assigning images and specimen tracks.

    The CETS dataset says what each file is, and the minimal RO-Crate for the same
    entry says which dataset it is in.

    Args:
        cets_path: Path to the CETS dataset json file.
        crate_path: Directory of the minimal RO-Crate for the same entry.
        output_path: Where to write the yaml. Defaults to the configured
            modification config directory, named after the accession ID.

    Returns:
        The path the config was written to.
    """

    with open(cets_path, encoding="utf-8") as f:
        cets_dataset = dict_to_cets_model(json.load(f), cets_models.Dataset)
    crate = read_minimal_crate(crate_path)

    images, excluded = find_cets_images(cets_dataset)
    placed, unplaced = assign_images_to_datasets(images, crate)
    excluded = [
        FileNote(crate_file_path(note.path, crate.accession_id), note.reason)
        for note in excluded
    ]
    # A file can be named more than once, e.g. a gain reference shared by regions.
    left_out = list(
        {note.path: note for note in excluded + unplaced if note.path not in placed}.values()
    )

    if not placed:
        reasons = Counter(note.reason for note in left_out)
        raise ValueError(
            "No image in the CETS dataset could be assigned. Is this the minimal "
            f"RO-Crate for the same entry? Reasons: {dict(reasons) or 'no image files in CETS'}"
        )

    plan = plan_specimen_tracks({path: item.image for path, item in placed.items()})
    datasets = group_by_dataset(placed, plan)
    config = build_modification_config(datasets, crate, plan)
    unlinked = [FileNote(path, reason) for path, reason in plan.unlinked.items()]

    if output_path is None:
        name = crate.accession_id or cets_dataset.name or Path(cets_path).stem
        output_path = get_settings().default_modification_config_dir / f"{name}.yaml"

    write_modification_config(
        config, unlinked, left_out, Path(output_path), Path(cets_path).name, crate.accession_id
    )

    _log_summary(placed, plan, datasets, crate)
    if unlinked:
        logger.warning(f"{len(unlinked)} image(s) have no source link; see the top of the config.")
    if left_out:
        logger.warning(f"{len(left_out)} file(s) not assigned; see the top of the config.")
    if plan.files:
        logger.warning("Replace the TODO biosample and specimen preparation before applying the config.")
    logger.info(f"Saved modification config to {output_path}")

    return Path(output_path)
