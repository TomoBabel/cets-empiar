import csv
import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote


# The @id ro-crate-ingest gives the dataset holding files no image set claims.
DEFAULT_DATASET_ID = "#d0"

# File list columns are identified by property, not by header name.
FILE_PATH_PROPERTY = "http://bia/filePath"
DATASET_PROPERTY = "http://schema.org/isPartOf"


@dataclass(frozen=True)
class MinimalCrate:
    accession_id: str | None
    dataset_names: dict[str, str]
    """Dataset @id -> name."""
    dataset_of_file: dict[str, str]
    """File list path -> dataset @id."""


def _entities_of_type(graph: list[dict], entity_type: str) -> list[dict]:

    matches = []
    for entity in graph:
        types = entity.get("@type", [])
        if entity_type in ([types] if isinstance(types, str) else types):
            matches.append(entity)
    return matches


def read_minimal_crate(crate_path: Path) -> MinimalCrate:
    """Read the accession, datasets, and which dataset each listed file is in."""

    metadata_path = Path(crate_path) / "ro-crate-metadata.json"
    if not metadata_path.is_file():
        raise FileNotFoundError(f"No ro-crate-metadata.json found in {crate_path}")

    graph = json.loads(metadata_path.read_text(encoding="utf-8"))["@graph"]
    entities = {entity["@id"]: entity for entity in graph}

    file_lists = _entities_of_type(graph, "bia:FileList")
    if len(file_lists) != 1:
        raise ValueError(f"Expected one file list in {metadata_path}, found {len(file_lists)}")
    file_list = file_lists[0]

    column_names = {}
    for reference in entities[file_list["tableSchema"]["@id"]]["column"]:
        column = entities[reference["@id"]]
        column_names[column.get("propertyUrl")] = column["columnName"]

    missing = {FILE_PATH_PROPERTY, DATASET_PROPERTY} - column_names.keys()
    if missing:
        raise ValueError(f"The file list has no column for: {', '.join(sorted(missing))}")

    file_list_path = Path(crate_path) / unquote(file_list["@id"])
    with open(file_list_path, newline="", encoding="utf-8") as f:
        dataset_of_file = {
            row[column_names[FILE_PATH_PROPERTY]]: row[column_names[DATASET_PROPERTY]]
            for row in csv.DictReader(f, delimiter="\t")
        }

    studies = _entities_of_type(graph, "bia:Study")

    return MinimalCrate(
        accession_id=studies[0].get("accessionId") if studies else None,
        dataset_names={
            entity["@id"]: entity.get("name")
            for entity in _entities_of_type(graph, "bia:Dataset")
        },
        dataset_of_file=dataset_of_file,
    )
