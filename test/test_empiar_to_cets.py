import json
import pytest
import shutil
import tempfile
import yaml

from pathlib import Path
from unittest.mock import patch
from cets_empiar.empiar_to_cets import empiar_conversion
from cets_empiar.empiar_to_cets.conversion.entity_conversion.tomogram import image_3d_geometry
from cets_empiar.empiar_to_cets.parsing import metadata_parsing


@pytest.fixture
def test_with_metadata_definition_path(input_data_dir):
    """Path to simulated definition YAML"""
    return input_data_dir / "test_with_metadata_definition.yaml"


@pytest.fixture
def test_without_metadata_definition_path(input_data_dir):
    """Path to simulated definition YAML"""
    return input_data_dir / "test_without_metadata_definition.yaml"


@pytest.fixture
def empiar_files(input_data_dir):
    """Paths of the files in the simulated EMPIAR entry"""
    with open(input_data_dir / "empiar_file_list.json") as f:
        return [f"data/{file['path']}" for file in json.load(f)["files"]]


@pytest.fixture
def mdoc_content(input_data_dir):
    """Load simulated MDOC content"""
    with open(input_data_dir / "TS_001.mdoc") as f:
        return f.read()


@pytest.fixture
def expected_cets_output_with_metadata(output_data_dir):
    """Load expected CETS output"""
    with open(output_data_dir / "expected_cets_output_with_metadata.json") as f:
        return json.load(f)


@pytest.fixture
def expected_cets_output_without_metadata(output_data_dir):
    """Load expected CETS output"""
    with open(output_data_dir / "expected_cets_output_without_metadata.json") as f:
        return json.load(f)


@pytest.fixture
def mock_mrc_header():
    """Simulated MRC header data"""
    return {
        "dimensions": (500, 500, 100),
        "pixel_size": [10.0, 10.0, 10.0]
    }


@pytest.fixture
def temp_output_dir():
    """Create temporary output directory"""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


def _axis_units(image):
    return [[axis["axis_unit"] for axis in cs["axes"]] for cs in image["coordinate_systems"]]


def compare_cets_output(actual_path, expected_path):
    """
    Compare CETS JSON output to expected output.
    """
    with open(actual_path) as f:
        actual = json.load(f)
    
    with open(expected_path) as f:
        expected = json.load(f)
    
    # Compare dataset name
    assert actual["name"] == expected["name"], f"Dataset name mismatch: {actual['name']} != {expected['name']}"
    
    # Compare regions count
    assert len(actual["regions"]) == len(expected["regions"]), \
        f"Number of regions mismatch: {len(actual['regions'])} != {len(expected['regions'])}"
    
    for i, (actual_region, expected_region) in enumerate(zip(actual["regions"], expected["regions"])):
        # Region ID
        assert actual_region["id"] == expected_region["id"], \
            f"Region {i} ID mismatch: {actual_region['id']} != {expected_region['id']}"
        
        # Movie stack collection
        if "movie_stack_collection" in expected_region:
            assert "movie_stack_collection" in actual_region, f"Region {i} missing movie_stack_collection"
            
            actual_msc = actual_region["movie_stack_collection"]
            expected_msc = expected_region["movie_stack_collection"]
            
            # Movie stacks
            actual_ms_list = actual_msc["movie_stacks"]
            expected_ms_list = expected_msc["movie_stacks"]
            assert len(actual_ms_list) == len(expected_ms_list), \
                f"Region {i} movie_stacks count mismatch: {len(actual_ms_list)} != {len(expected_ms_list)}"
            
            for j, (actual_ms, expected_ms) in enumerate(zip(actual_ms_list, expected_ms_list)):
                assert actual_ms["id"] == expected_ms["id"], \
                    f"Region {i} movie_stack {j} ID mismatch"
                
                # Stacks within movie stack
                actual_stacks = actual_ms["stacks"]
                expected_stacks = expected_ms["stacks"]
                assert len(actual_stacks) == len(expected_stacks), \
                    f"Region {i} movie_stack {j} stacks count: {len(actual_stacks)} != {len(expected_stacks)}"
                
                for k, (actual_stack, expected_stack) in enumerate(zip(actual_stacks, expected_stacks)):
                    assert actual_stack["id"] == expected_stack["id"], \
                        f"Stack {k} ID mismatch: {actual_stack['id']} != {expected_stack['id']}"
                    assert actual_stack["path"] == expected_stack["path"], \
                        f"Stack {k} path mismatch"
                    
                    # Images within stack
                    actual_images = actual_stack["images"]
                    expected_images = expected_stack["images"]
                    assert len(actual_images) == len(expected_images), \
                        f"Stack {k} images count: {len(actual_images)} != {len(expected_images)}"
                    
                    for m, (actual_img, expected_img) in enumerate(zip(actual_images, expected_images)):
                        assert actual_img["width"] == expected_img["width"], \
                            f"Stack {k} image {m} width mismatch"
                        assert actual_img["height"] == expected_img["height"], \
                            f"Stack {k} image {m} height mismatch"
                        assert actual_img["nominal_tilt_angle"] == expected_img["nominal_tilt_angle"], \
                            f"Stack {k} image {m} tilt_angle mismatch"
                        assert actual_img["accumulated_dose"] == expected_img["accumulated_dose"], \
                            f"Stack {k} image {m} accumulated_dose mismatch"
                        assert actual_img["section"] == expected_img["section"], \
                            f"Stack {k} image {m} section mismatch"
        
        # Tilt series
        if "tilt_series" in expected_region:
            assert "tilt_series" in actual_region, f"Region {i} missing tilt_series"
            
            actual_ts_list = actual_region["tilt_series"]
            expected_ts_list = expected_region["tilt_series"]
            assert len(actual_ts_list) == len(expected_ts_list), \
                f"Region {i} tilt_series count: {len(actual_ts_list)} != {len(expected_ts_list)}"
            
            for j, (actual_ts, expected_ts) in enumerate(zip(actual_ts_list, expected_ts_list)):
                assert actual_ts["id"] == expected_ts["id"], \
                    f"Tilt series {j} ID mismatch: {actual_ts['id']} != {expected_ts['id']}"
                assert actual_ts["path"] == expected_ts["path"], \
                    f"Tilt series {j} path mismatch"
                assert actual_ts["movie_stack_series_id"] == expected_ts["movie_stack_series_id"], \
                    f"Tilt series {j} movie_stack_series_id mismatch"
                
                # Tilt series images
                actual_ts_images = actual_ts["images"]
                expected_ts_images = expected_ts["images"]
                assert len(actual_ts_images) == len(expected_ts_images), \
                    f"Tilt series {j} images count: {len(actual_ts_images)} != {len(expected_ts_images)}"
                
                for m, (actual_img, expected_img) in enumerate(zip(actual_ts_images, expected_ts_images)):
                    assert actual_img["width"] == expected_img["width"], \
                        f"Tilt series {j} image {m} width mismatch"
                    assert actual_img["height"] == expected_img["height"], \
                        f"Tilt series {j} image {m} height mismatch"
                    assert actual_img["nominal_tilt_angle"] == expected_img["nominal_tilt_angle"], \
                        f"Tilt series {j} image {m} tilt_angle: {actual_img['nominal_tilt_angle']} != {expected_img['nominal_tilt_angle']}"
                    assert actual_img["accumulated_dose"] == expected_img["accumulated_dose"], \
                        f"Tilt series {j} image {m} accumulated_dose mismatch"
                    assert actual_img["section"] == expected_img["section"], \
                        f"Tilt series {j} image {m} section mismatch"
                    assert actual_img["id"] == expected_img["id"], \
                        f"Tilt series {j} image {m} id mismatch"
                    assert actual_img["movie_stack_id"] == expected_img["movie_stack_id"], \
                        f"Tilt series {j} image {m} movie_stack_id mismatch"
        
        # Tomograms
        if "tomograms" in expected_region:
            assert "tomograms" in actual_region, f"Region {i} missing tomograms"
            
            actual_tomo_list = actual_region["tomograms"]
            expected_tomo_list = expected_region["tomograms"]
            assert len(actual_tomo_list) == len(expected_tomo_list), \
                f"Region {i} tomograms count: {len(actual_tomo_list)} != {len(expected_tomo_list)}"
            
            for j, (actual_tomo, expected_tomo) in enumerate(zip(actual_tomo_list, expected_tomo_list)):
                assert actual_tomo["id"] == expected_tomo["id"], \
                    f"Tomogram {j} ID mismatch: {actual_tomo['id']} != {expected_tomo['id']}"
                assert actual_tomo["path"] == expected_tomo["path"], \
                    f"Tomogram {j} path mismatch"
                assert actual_tomo["width"] == expected_tomo["width"], \
                    f"Tomogram {j} width: {actual_tomo['width']} != {expected_tomo['width']}"
                assert actual_tomo["height"] == expected_tomo["height"], \
                    f"Tomogram {j} height: {actual_tomo['height']} != {expected_tomo['height']}"
                assert actual_tomo["depth"] == expected_tomo["depth"], \
                    f"Tomogram {j} depth: {actual_tomo['depth']} != {expected_tomo['depth']}"
                assert actual_tomo["tilt_series_id"] == expected_tomo["tilt_series_id"], \
                    f"Tomogram {j} tilt_series_id mismatch"
                
                # Coordinate systems
                assert len(actual_tomo["coordinate_systems"]) == len(expected_tomo["coordinate_systems"]), \
                    f"Tomogram {j} coordinate_systems count mismatch"
                
                assert _axis_units(actual_tomo) == _axis_units(expected_tomo), \
                    f"Tomogram {j} axis units mismatch"
                
                # Coordinate transformations
                assert len(actual_tomo["coordinate_transformations"]) == len(expected_tomo["coordinate_transformations"]), \
                    f"Tomogram {j} coordinate_transformations count mismatch"
    
    # Check averages
    assert len(actual.get("averages", [])) == len(expected.get("averages", [])), \
        "Averages count mismatch"
    
    return True


@pytest.fixture
def convert(input_data_dir, mock_mrc_header, temp_output_dir, write_empiar_crate):
    """Run a conversion with downloads and header reading simulated."""

    def download(accession_id, file_path):
        # A temporary copy, so that the original does not get deleted
        temp_file = tempfile.NamedTemporaryFile(mode="w", suffix=".mdoc", delete=False)
        shutil.copy(input_data_dir / "TS_001.mdoc", temp_file.name)
        return temp_file.name

    def run(definition_path, files, accession_id="EMPIAR-99999"):
        # The header of the tilt series stack: the image size of the mdoc, 3 sections
        stack_header = {"dimensions": (3840, 2730, 3), "pixel_size": [1.0, 1.0, 1.0]}
        crate_path = write_empiar_crate(files, accession_id)
        with patch("cets_empiar.empiar_to_cets.utils.metadata_utils.download_file_from_empiar", download), \
             patch("cets_empiar.empiar_to_cets.conversion.entity_conversion.tomogram.read_mrc_header",
                   return_value=mock_mrc_header), \
             patch("cets_empiar.empiar_to_cets.conversion.entity_conversion.tilt_series_and_movie.read_mrc_header",
                   return_value=stack_header):
            empiar_conversion.convert_empiar_entry_to_cets(
                definition_path=definition_path,
                crate_path=crate_path,
                cets_output_dir=temp_output_dir
            )
        output_path = temp_output_dir / "dataset" / "EMPIAR-99999.json"
        assert output_path.exists(), "CETS output file not created"
        return output_path

    return run


def write_definition(tmp_path, **specimen):
    path = tmp_path / "definition.yaml"
    path.write_text(yaml.safe_dump(
        {"accession_id": "EMPIAR-99999", "specimens": [{"name": "TestRegion_TS_001", **specimen}]}
    ))
    return path


FILES_OF_TS_001 = {
    "frames": "data/test_data/frames/TS_001_*.tif",
    "metadata": "data/test_data/metadata/TS_001.mdoc",
    "tilt_series": "data/test_data/tiltseries/TS_001.st",
    "tomogram": "data/test_data/tomograms/TS_001.mrc",
}


def test_empiar_to_cets_conversion_with_metadata(
    test_with_metadata_definition_path,
    empiar_files,
    output_data_dir,
    convert
):
    """Test complete EMPIAR to CETS conversion with metadata"""

    actual_output_path = convert(test_with_metadata_definition_path, empiar_files)

    assert compare_cets_output(actual_output_path, output_data_dir / "expected_cets_output_with_metadata.json")


def test_empiar_to_cets_conversion_without_metadata(
    test_without_metadata_definition_path,
    empiar_files,
    output_data_dir,
    convert
):
    """Test complete EMPIAR to CETS conversion without metadata"""

    actual_output_path = convert(test_without_metadata_definition_path, empiar_files)

    assert compare_cets_output(actual_output_path, output_data_dir / "expected_cets_output_without_metadata.json")


def test_movies_the_tilt_series_did_not_use_are_still_movie_stacks(tmp_path, empiar_files, convert):

    discarded = "data/test_data/frames/TS_001_00004_4.0.tif"

    output = convert(write_definition(tmp_path, **FILES_OF_TS_001), empiar_files + [discarded])

    region = json.loads(output.read_text())["regions"][0]
    stacks = region["movie_stack_collection"]["movie_stacks"][0]["stacks"]
    tilt_images = region["tilt_series"][0]["images"]
    assert len(stacks) == 4
    assert stacks[3]["path"].endswith(discarded)
    assert stacks[3]["images"] == []
    assert [image["movie_stack_id"] for image in tilt_images] == [stack["id"] for stack in stacks[:3]]


def test_segmentations_point_to_the_tomogram(tmp_path, empiar_files, convert):

    masks = ["data/test_data/labels/TS_001_membranes.mrc", "data/test_data/labels/TS_001_ribosomes.mrc"]
    definition = write_definition(
        tmp_path, **FILES_OF_TS_001, segmentation="data/test_data/labels/TS_001_*.mrc"
    )

    region = json.loads(convert(definition, empiar_files + masks).read_text())["regions"][0]

    assert [a["annotation_type"] for a in region["annotations"]] == ["segmentation_mask_3D"] * 2
    assert [a["name"] for a in region["annotations"]] == ["TS_001_membranes", "TS_001_ribosomes"]
    assert all(a["source_tomogram_id"] == region["tomograms"][0]["id"] for a in region["annotations"])
    assert region["annotations"][0]["path"].endswith(masks[0])
    assert region["annotations"][0]["width"] == 500


def test_tomogram_alone_needs_no_tilt_series(tmp_path, empiar_files, convert):

    definition = write_definition(tmp_path, tomogram=FILES_OF_TS_001["tomogram"])

    region = json.loads(convert(definition, empiar_files).read_text())["regions"][0]

    assert region["movie_stack_collection"] is None
    assert region["tilt_series"] == []
    assert region["tomograms"][0]["tilt_series_id"] is None


def test_mdoc_naming_movies_the_pattern_misses_is_an_error(tmp_path, empiar_files, convert):

    definition = write_definition(
        tmp_path, **{**FILES_OF_TS_001, "frames": "data/test_data/frames/TS_001_00001_*.tif"}
    )

    with pytest.raises(ValueError, match="the frames pattern does not match"):
        convert(definition, empiar_files)


def test_crate_for_another_entry_is_rejected(tmp_path, empiar_files, convert):

    definition = write_definition(tmp_path, **FILES_OF_TS_001)

    with pytest.raises(ValueError, match="the RO-Crate is for EMPIAR-11111"):
        convert(definition, empiar_files, accession_id="EMPIAR-11111")


def test_a_voxel_size_of_zero_in_the_header_is_not_recorded():

    header = {"dimensions": (10, 10, 5), "pixel_size": [0.0, 0.0, 0.0]}
    with patch("cets_empiar.empiar_to_cets.conversion.entity_conversion.tomogram.read_mrc_header",
               return_value=header):
        geometry = image_3d_geometry("EMPIAR-99999", "data/labels/a.mrc")

    assert (geometry["width"], geometry["depth"]) == (10, 5)
    assert geometry["coordinate_transformations"] == []
    assert [system.name for system in geometry["coordinate_systems"]] == ["default_image_voxel"]


def test_tilt_angles_named_in_the_definition_order_the_tilt_series(convert, empiar_files, tmp_path):

    definition = write_definition(
        tmp_path, **FILES_OF_TS_001, tilt_angles="data/test_data/tiltseries/TS_001.rawtlt"
    )
    files = empiar_files + ["data/test_data/tiltseries/TS_001.rawtlt"]

    with patch("cets_empiar.empiar_to_cets.utils.metadata_utils.load_rawtlt_file",
               return_value=[-2.0, 0.0, 2.0]):
        output = json.loads(convert(definition, files).read_text())

    images = output["regions"][0]["tilt_series"][0]["images"]
    assert [image["section"] for image in images] == [0, 1, 2]
    assert [image["nominal_tilt_angle"] for image in images] == [-2.0, 0.0, 2.0]
    assert [image["acquisition_order"] for image in images] == [2, 0, 1]
