import pytest
from pydantic import ValidationError

from cets_empiar.empiar_to_cets.parsing.file_matching import find_specimens
from cets_empiar.empiar_to_cets.parsing.yaml_parsing import EntryDefinition


FILES = [
    "data/frames/TS_001_00002_2.0.tif",
    "data/frames/TS_001_00001_0.0.tif",
    "data/frames/TS_002_00001_0.0.tif",
    "data/st/TS_001.st",
    "data/st/TS_002.st",
    "data/tomo/TS_001_rec.mrc",
    "data/tomo/TS_002_rec.mrc",
]

TEMPLATED = {
    "name": "Control_{id}",
    "frames": "data/frames/TS_{id}_*.tif",
    "tilt_series": "data/st/TS_{id}.st",
    "tomogram": "data/tomo/TS_{id}_rec.mrc",
}


def definition(*specimens):
    return EntryDefinition.model_validate({"accession_id": "EMPIAR-1", "specimens": list(specimens)})


def test_id_gives_one_specimen_for_each_value():

    specimens, problems = find_specimens(definition(TEMPLATED), FILES)

    assert [specimen.name for specimen in specimens] == ["Control_001", "Control_002"]
    assert specimens[0].frames == ["data/frames/TS_001_00001_0.0.tif", "data/frames/TS_001_00002_2.0.tif"]
    assert specimens[1].tilt_series == "data/st/TS_002.st"
    assert specimens[1].tomogram == "data/tomo/TS_002_rec.mrc"
    assert problems == []


def test_block_without_id_is_one_specimen_with_any_number_of_segmentations():

    files = ["data/tomo/cent1.mrc", "data/labels/cent1_a.mrc", "data/labels/cent1_b.mrc", "data/labels/cent10_a.mrc"]
    block = {"name": "centrosome_01", "tomogram": "data/tomo/cent1.mrc", "segmentation": "data/labels/cent1_*.mrc"}

    specimens, problems = find_specimens(definition(block), files)

    assert specimens[0].segmentation == ["data/labels/cent1_a.mrc", "data/labels/cent1_b.mrc"]
    assert problems == []


def test_missing_and_unclaimed_files_are_reported():

    files = [path for path in FILES if path != "data/tomo/TS_002_rec.mrc"] + ["data/frames/TS_003_00001_0.0.tif"]

    specimens, problems = find_specimens(definition(TEMPLATED), files)

    assert [specimen.name for specimen in specimens] == ["Control_001", "Control_002"]
    assert specimens[1].tomogram is None
    assert "Control_002: no file for tomogram (data/tomo/TS_{id}_rec.mrc)" in problems
    assert any("TS_003_00001" in problem and "belong to no specimen" in problem for problem in problems)


def test_file_in_two_specimens_is_reported():

    block = {"name": "a", "tomogram": "data/tomo/TS_001_rec.mrc"}

    _, problems = find_specimens(definition(block, {**block, "name": "b"}), FILES)

    assert any("more than one specimen" in problem for problem in problems)


def test_pattern_for_one_file_matching_several_is_an_error():

    with pytest.raises(ValueError, match="tilt_series must match one file"):
        find_specimens(definition({"name": "a", "tilt_series": "data/st/*.st"}), FILES)


def test_star_does_not_cross_folders():

    specimens, problems = find_specimens(definition({"name": "a", "frames": "data/*.tif"}), FILES)

    assert specimens == []
    assert problems == ["a: no file for frames (data/*.tif)"]


@pytest.mark.parametrize("specimen", [
    {"name": "a", "tomogram": "data/a.mrc", "tilt-series": "data/a.st"},   # misspelled field
    {"name": "a", "tomogram": "data/TS_{id}.mrc"},                        # {id} not in the name
    {"name": "TS_{id}", "tomogram": "data/a.mrc"},                        # no file uses {id}
    {"name": "a", "metadata": "data/a.mdoc"},                             # no images
])
def test_unusable_specimen_is_rejected(specimen):

    with pytest.raises(ValidationError):
        definition(specimen)


def test_definition_in_the_old_format_is_rejected():

    with pytest.raises(ValidationError):
        EntryDefinition.model_validate({"accession_id": "EMPIAR-1", "regions": [{"name": "a"}]})
