import logging

import pytest
from unittest.mock import patch

from cets_empiar.empiar_to_cets.conversion.entity_conversion.tilt_series_and_movie import (
    create_cets_tilt_and_movie_families,
)
from cets_empiar.empiar_to_cets.parsing import metadata_parsing
from cets_empiar.empiar_to_cets.parsing.file_matching import SpecimenFiles
from cets_empiar.empiar_to_cets.parsing.yaml_parsing import SpecimenDefinition


MODULE = "cets_empiar.empiar_to_cets.conversion.entity_conversion.tilt_series_and_movie"
# Tilts in the order acquired: 0, 2 and -2 degrees.
ANGLES_AS_ACQUIRED = [-0.01, 1.99, -2.01]
FRAMES = [f"data/frames/TS_001_{name}.tif" for name in ("00001_0.0", "00002_2.0", "00003_-2.0")]


@pytest.fixture
def mdoc():
    sections = [
        metadata_parsing.ZValueSection(
            z_value=z, tilt_angle=angle, sub_frame_path=f"X:\\frames\\{FRAMES[z].rsplit('/', 1)[1]}",
            num_sub_frames=2, prior_record_dose=10.0 * z, frame_doses_and_number=[0.5, 2],
        )
        for z, angle in enumerate(ANGLES_AS_ACQUIRED)
    ]
    return metadata_parsing.MdocFile(filename="a.mdoc", image_size=[5760, 4092], z_sections=sections)


def convert(mdoc, tilt_angles, sections_in_stack=3):

    specimen = SpecimenFiles(
        "TS_001", frames=FRAMES, tilt_series="data/TS_001.st",
        tilt_angles="data/TS_001.rawtlt" if tilt_angles else None,
    )
    header = {"dimensions": (4092, 5760, sections_in_stack), "pixel_size": [1.0, 1.0, 1.0]}
    with patch(f"{MODULE}.read_mrc_header", return_value=header):
        collection, tilt_series = create_cets_tilt_and_movie_families(
            "EMPIAR-99999", specimen, mdoc, tilt_angles
        )
    movies = {stack.id: stack.path.rsplit("/", 1)[1] for stack in collection.movie_stacks[0].stacks}
    return movies, tilt_series.images


def test_each_section_gets_the_movie_dose_and_order_of_its_angle(mdoc):

    movies, images = convert(mdoc, [-2.0, 0.0, 2.0])

    assert [image.section for image in images] == [0, 1, 2]
    assert [image.id for image in images] == [f"TS_001_tilt_image_00{i}" for i in range(3)]
    assert [image.nominal_tilt_angle for image in images] == [-2.0, 0.0, 2.0]
    assert [movies[image.movie_stack_id] for image in images] == [
        "TS_001_00003_-2.0.tif", "TS_001_00001_0.0.tif", "TS_001_00002_2.0.tif"
    ]
    assert [image.acquisition_order for image in images] == [2, 0, 1]
    assert [image.accumulated_dose for image in images] == [21.0, 1.0, 11.0]
    # Taken from the stack's header, not from the mdoc
    assert (images[0].width, images[0].height) == (4092, 5760)


def test_a_movie_left_out_of_the_stack_has_no_tilt_image(mdoc, caplog):

    caplog.set_level(logging.INFO)
    movies, images = convert(mdoc, [-2.0, 0.0], sections_in_stack=2)

    assert len(movies) == 3
    assert "TS_001_00002_2.0.tif" not in [movies[image.movie_stack_id] for image in images]
    assert "1 mdoc tilt(s) are not in the tilt series" in caplog.text


def test_a_section_the_mdoc_does_not_list_is_kept_without_a_movie(mdoc, caplog):

    _, images = convert(mdoc, [-4.0, -2.0, 0.0])

    assert (images[0].section, images[0].nominal_tilt_angle) == (0, -4.0)
    assert images[0].movie_stack_id is None and images[0].acquisition_order is None
    assert "no tilt for 1 section(s)" in caplog.text


def test_angles_must_be_as_many_as_the_sections_of_the_stack(mdoc):

    with pytest.raises(ValueError, match="2 angles, but the tilt series has 3 sections"):
        convert(mdoc, [-2.0, 0.0], sections_in_stack=3)


def test_without_angles_a_stack_that_differs_from_the_mdoc_is_reported(mdoc, caplog):

    _, images = convert(mdoc, None, sections_in_stack=2)

    assert [image.section for image in images] == [0, 1, 2]
    assert [image.acquisition_order for image in images] == [0, 1, 2]
    assert "section numbers are unreliable" in caplog.text


def test_tilt_angles_need_a_tilt_series():

    with pytest.raises(ValueError, match="tilt_angles but no tilt_series"):
        SpecimenDefinition(name="a", frames="data/*.tif", tilt_angles="data/a.rawtlt")
