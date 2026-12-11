import yaml

from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field, model_validator


ID_PLACEHOLDER = "{id}"

# The fields naming files, in processing order.
FILE_FIELDS = ("frames", "metadata", "tilt_series", "tilt_angles", "tomogram", "segmentation")
# These describe images, and are not images themselves.
METADATA_FIELDS = ("metadata", "tilt_angles")
# These may match several files; the others must match one.
MULTI_FILE_FIELDS = ("frames", "segmentation")


class SpecimenDefinition(BaseModel):
    """The files of one specimen, which becomes one CETS region."""

    model_config = ConfigDict(extra="forbid")

    name: str
    frames: str | None = None
    metadata: str | None = None # an mdoc file of the tilt series
    tilt_series: str | None = None
    tilt_angles: str | None = None # a .rawtlt file: one angle for each section of tilt_series
    tomogram: str | None = None
    segmentation: str | None = None

    def patterns(self) -> dict[str, str]:
        return {name: getattr(self, name) for name in FILE_FIELDS if getattr(self, name)}

    @model_validator(mode="after")
    def check_patterns(self):
        patterns = self.patterns()
        if not set(patterns) - set(METADATA_FIELDS):
            raise ValueError(f"specimen '{self.name}' names no image files")
        if self.tilt_angles and not self.tilt_series:
            raise ValueError(f"specimen '{self.name}' has tilt_angles but no tilt_series")

        templated = [name for name, pattern in patterns.items() if ID_PLACEHOLDER in pattern]
        if ID_PLACEHOLDER in self.name and not templated:
            raise ValueError(f"specimen '{self.name}' has {{id}} in its name but in none of its files")
        if templated and ID_PLACEHOLDER not in self.name:
            raise ValueError(f"specimen '{self.name}' uses {{id}} in {templated} but not in its name")
        return self


class EntryDefinition(BaseModel):

    model_config = ConfigDict(extra="forbid")

    accession_id: str = Field(pattern=r"^EMPIAR-\d+$")
    specimens: list[SpecimenDefinition] = Field(min_length=1)


def load_empiar_definition(yaml_path: Path) -> EntryDefinition:
    """
    Read a definition file, which says which files make up each specimen.

    Paths are written as in the file list of the entry's RO-Crate (e.g.
    `data/tomograms/a.mrc`). `*` matches within one folder or file name. With
    `{id}` in a specimen's name, its block describes one specimen for each value
    of `{id}` found among the files; without it, the block describes one specimen.
    """

    with open(yaml_path, encoding="utf-8") as f:
        return EntryDefinition.model_validate(yaml.safe_load(f))
