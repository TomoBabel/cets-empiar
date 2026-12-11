import re

from collections import Counter
from dataclasses import dataclass, field

from cets_empiar.empiar_to_cets.parsing.yaml_parsing import (
    ID_PLACEHOLDER,
    MULTI_FILE_FIELDS,
    EntryDefinition,
    SpecimenDefinition,
)


@dataclass
class SpecimenFiles:
    """The files found for one specimen."""

    name: str
    frames: list[str] = field(default_factory=list)
    metadata: str | None = None
    tilt_series: str | None = None
    tilt_angles: str | None = None
    tomogram: str | None = None
    segmentation: list[str] = field(default_factory=list)

    def all_files(self) -> list[str]:
        single = [self.metadata, self.tilt_series, self.tilt_angles, self.tomogram]
        return self.frames + [path for path in single if path] + self.segmentation


def pattern_regex(pattern: str, specimen_id: str | None = None) -> re.Pattern:
    """
    The regular expression for a definition file pattern. `{id}` is replaced by
    specimen_id if given, and otherwise captured as the group "id".
    """

    parts = []
    captured = False
    for token in re.split(r"(\*|\{id\})", pattern):
        if token == "*":
            parts.append("[^/]*")
        elif token != ID_PLACEHOLDER:
            parts.append(re.escape(token))
        elif specimen_id is not None:
            parts.append(re.escape(specimen_id))
        elif captured:
            parts.append("(?P=id)")
        else:
            parts.append("(?P<id>[^/]+?)")
            captured = True
    return re.compile("".join(parts))


def _matching(paths: list[str], pattern: str, specimen_id: str | None = None) -> list[str]:

    regex = pattern_regex(pattern, specimen_id)
    return [path for path in paths if regex.fullmatch(path)]


def _specimen_ids(block: SpecimenDefinition, paths: list[str]) -> list[str]:
    """
    The values of {id} found for a block. They are read from the patterns that
    match one file where possible, as those leave no doubt where {id} ends.
    """

    templated = {name: p for name, p in block.patterns().items() if ID_PLACEHOLDER in p}
    single = [p for name, p in templated.items() if name not in MULTI_FILE_FIELDS]

    ids = set()
    for pattern in single or templated.values():
        regex = pattern_regex(pattern)
        ids.update(match["id"] for match in map(regex.fullmatch, paths) if match)
    return sorted(ids)


def _specimen_files(
    block: SpecimenDefinition,
    specimen_id: str | None,
    paths: list[str],
    problems: list[str],
) -> SpecimenFiles:

    name = block.name if specimen_id is None else block.name.replace(ID_PLACEHOLDER, specimen_id)
    specimen = SpecimenFiles(name)

    for field_name, pattern in block.patterns().items():
        matches = _matching(paths, pattern, specimen_id)
        if not matches:
            problems.append(f"{name}: no file for {field_name} ({pattern})")
        elif field_name in MULTI_FILE_FIELDS:
            setattr(specimen, field_name, matches)
        elif len(matches) > 1:
            raise ValueError(
                f"{name}: {field_name} must match one file, but matches {len(matches)}: {matches[:3]}"
            )
        else:
            setattr(specimen, field_name, matches[0])

    return specimen


def find_specimens(
    definition: EntryDefinition,
    file_paths: list[str],
) -> tuple[list[SpecimenFiles], list[str]]:
    """
    Find the files of each specimen described by a definition.

    Returns:
        The specimens, and messages about anything that did not match as expected.
    """

    paths = sorted(file_paths)
    specimens: list[SpecimenFiles] = []
    problems: list[str] = []

    for block in definition.specimens:
        templated = ID_PLACEHOLDER in block.name
        ids = _specimen_ids(block, paths) if templated else [None]
        if not ids:
            problems.append(f"{block.name}: no files match its patterns")

        for specimen_id in ids:
            specimen = _specimen_files(block, specimen_id, paths, problems)
            if set(specimen.all_files()) - {specimen.metadata, specimen.tilt_angles}:
                specimens.append(specimen)

    name_counts = Counter(specimen.name for specimen in specimens)
    repeated = [name for name, count in name_counts.items() if count > 1]
    if repeated:
        raise ValueError(f"Specimen names must be unique, but these are repeated: {repeated}")

    file_counts = Counter(path for specimen in specimens for path in specimen.all_files())
    shared = [path for path, count in file_counts.items() if count > 1]
    if shared:
        problems.append(f"{len(shared)} file(s) belong to more than one specimen, e.g. {shared[:3]}")

    # Files that look like a specimen's but whose {id} gave them to none.
    for block in definition.specimens:
        for pattern in block.patterns().values():
            if ID_PLACEHOLDER not in pattern:
                continue
            unclaimed = [path for path in _matching(paths, pattern) if path not in file_counts]
            if unclaimed:
                problems.append(
                    f"{len(unclaimed)} file(s) match {pattern} but belong to no specimen, e.g. {unclaimed[:3]}"
                )

    return specimens, problems
