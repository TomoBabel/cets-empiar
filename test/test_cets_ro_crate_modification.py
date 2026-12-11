import json
import pytest
import yaml

import cets_data_model.models.models as cets_models

from cets_empiar.cets_ro_crate_modification.modification_config_generation import (
    generate_modification_config,
)


URL = "https://ftp.ebi.ac.uk/empiar/world_availability/99999/"

DATASET_NAMES = {
    "#frames": "Raw frames",
    "#stacks": "Tilt series",
    "#tomograms": "Tomograms",
    "#d0": "Default dataset",
}


def write_crate(directory, file_datasets, dataset_names=DATASET_NAMES):
    """Write the parts of a minimal RO-Crate that image assignment reads."""

    graph = [
        {"@id": "./", "@type": ["Dataset", "bia:Study"], "accessionId": "EMPIAR-99999"},
        {"@id": "file_list.tsv", "@type": ["File", "bia:FileList"], "tableSchema": {"@id": "_:ts0"}},
        {"@id": "_:ts0", "@type": ["csvw:Schema"], "column": [{"@id": "_:col0"}, {"@id": "_:col1"}]},
        {"@id": "_:col0", "@type": ["csvw:Column"], "columnName": "file_path", "propertyUrl": "http://bia/filePath"},
        {"@id": "_:col1", "@type": ["csvw:Column"], "columnName": "dataset", "propertyUrl": "http://schema.org/isPartOf"},
    ]
    graph += [
        {"@id": dataset_id, "@type": ["Dataset", "bia:Dataset"], "name": name}
        for dataset_id, name in dataset_names.items()
    ]

    directory.mkdir()
    (directory / "ro-crate-metadata.json").write_text(json.dumps({"@graph": graph}))
    rows = ["file_path\tdataset"] + [f"{path}\t{dataset}" for path, dataset in file_datasets.items()]
    (directory / "file_list.tsv").write_text("\n".join(rows) + "\n")

    return directory


def generate(tmp_path, crate, **dataset_fields):
    """Run the generation, returning the config and the text of the file."""

    cets_path = tmp_path / "cets.json"
    dataset = cets_models.Dataset(name="EMPIAR-99999", **dataset_fields)
    cets_path.write_text(json.dumps(dataset.model_dump(mode="json")))

    output_path = generate_modification_config(cets_path, crate, tmp_path / "config.yaml")
    text = output_path.read_text()

    return yaml.safe_load(text), text


def tracks(config):
    return config["specimen_tracks"]["literal_alias_mappings"]


def by_type(config):
    """File -> image type, over all datasets."""
    return {
        path: image_type
        for block in config["datasets"]
        for image_type, selector in block["images"]["by_type"].items()
        for path in selector.get("paths", []) + [p for g in selector.get("groups", []) for p in g["paths"]]
    }


def tomogram(path, tomogram_id="tomogram_1", **kwargs):
    return cets_models.Tomogram(id=tomogram_id, path=URL + path, **kwargs)


def movie_stacks(*paths, **collection_fields):
    stacks = [cets_models.MovieStack(id=f"stack_{i}", path=URL + path) for i, path in enumerate(paths)]
    return cets_models.MovieStackCollection(
        movie_stacks=[cets_models.MovieStackSeries(id="series_1", stacks=stacks)],
        **collection_fields,
    )


def test_images_are_typed_and_placed_by_the_crate_dataset(tmp_path):

    crate = write_crate(tmp_path / "minimal", {
        "data/frames/f1.tif": "#frames",
        "data/frames/f2.tif": "#frames",
        "data/ts.st": "#stacks",
        "data/ts.mdoc": "#stacks",
        "data/tomo.mrc": "#tomograms",
    })
    region = cets_models.Region(
        id="region_1",
        movie_stack_collection=movie_stacks("data/frames/f1.tif", "data/frames/f2.tif"),
        tilt_series=[cets_models.TiltSeries(id="ts_1", path=URL + "data/ts.st")],
        tomograms=[tomogram("data/tomo.mrc")],
    )

    config, _ = generate(tmp_path, crate, regions=[region])

    assert config["datasets"] == [
        {"name": "Raw frames", "images": {"by_type": {"frames": {"paths": ["data/frames/f1.tif", "data/frames/f2.tif"]}}}},
        {"name": "Tilt series", "images": {"by_type": {"tilt_series": {"paths": ["data/ts.st"]}}}},
        {"name": "Tomograms", "images": {"by_type": {"tomogram": {"paths": ["data/tomo.mrc"]}}}},
    ]
    assert tracks(config) == {
        "region_1": ["data/frames/f1.tif", "data/frames/f2.tif", "data/ts.st", "data/tomo.mrc"]
    }
    # What specimen tracks require is left as placeholders, referring to each other.
    assert config["specimen_defaults"]["biosample_title"] == config["rembis"]["biosamples"][0]["title"]
    assert config["specimen_defaults"]["specimen_imaging_preparation_protocol_titles"] == [
        config["rembis"]["specimen_imaging_preparation_protocols"][0]["title"]
    ]


def test_tilt_series_in_separate_files_is_one_image(tmp_path):

    crate = write_crate(tmp_path / "minimal", {"data/t1.mrc": "#stacks", "data/t2.mrc": "#stacks"})
    tilt_series = cets_models.TiltSeries(
        id="ts_1",
        images=[
            cets_models.TiltImage(id="image_1", path=URL + "data/t1.mrc"),
            cets_models.TiltImage(id="image_2", path=URL + "data/t2.mrc"),
        ],
    )

    config, _ = generate(tmp_path, crate, regions=[cets_models.Region(id="region_1", tilt_series=[tilt_series])])

    assert config["datasets"][0]["images"]["by_type"]["tilt_series"] == {
        "groups": [{"label": "tilt_series", "paths": ["data/t1.mrc", "data/t2.mrc"]}]
    }


def test_segmentation_in_default_dataset_moves_to_its_source_tomogram(tmp_path):

    crate = write_crate(tmp_path / "minimal", {
        "data/tomo.mrc": "#tomograms",
        "data/labels/mask[1].mrc": "#d0",
    })
    region = cets_models.Region(
        id="region_1",
        tomograms=[tomogram("data/tomo.mrc")],
        annotations=[cets_models.SegmentationMask3D(
            id="mask_1", path=URL + "data/labels/mask[1].mrc", source_tomogram_id="tomogram_1"
        )],
    )

    config, _ = generate(tmp_path, crate, regions=[region])

    assert config["datasets"] == [{
        "name": "Tomograms",
        "additional_files": {"patterns": ["data/labels/mask[[]1].mrc"]},
        "images": {"by_type": {
            "tomogram": {"paths": ["data/tomo.mrc"]},
            "segmentation": {"paths": ["data/labels/mask[1].mrc"]},
        }},
    }]


def test_files_not_assigned_are_listed_at_the_top_of_the_config(tmp_path):

    crate = write_crate(tmp_path / "minimal", {
        "data/tomo_1.mrc": "#tomograms",
        "data/gain.mrc": "#frames",
        "data/labels/mask.mrc": "#d0",
    })
    gain = cets_models.GainFile(path=URL + "data/gain.mrc")
    regions = [
        cets_models.Region(
            id="region_1",
            movie_stack_collection=movie_stacks(gain_file=gain),
            tomograms=[tomogram("data/tomo_1.mrc")],
            annotations=[cets_models.SegmentationMask3D(id="mask_1", path=URL + "data/labels/mask.mrc")],
        ),
        cets_models.Region(
            id="region_2",
            movie_stack_collection=movie_stacks(gain_file=gain),
            tomograms=[tomogram("data/tomo_2.mrc", tomogram_id="tomogram_2")],
        ),
    ]

    config, text = generate(tmp_path, crate, regions=regions)

    assert config["datasets"] == [
        {"name": "Tomograms", "images": {"by_type": {"tomogram": {"paths": ["data/tomo_1.mrc"]}}}}
    ]
    assert "# Not assigned (3):" in text
    assert text.count("data/gain.mrc") == 1
    assert "data/labels/mask.mrc  (segmentation in the Default dataset" in text
    assert "data/tomo_2.mrc  (not in the crate's file list)" in text


def test_particle_maps_and_half_maps_are_plain_images(tmp_path):

    crate = write_crate(tmp_path / "minimal", {
        "data/tomo.mrc": "#tomograms",
        "data/even.mrc": "#tomograms",
        "data/average.mrc": "#tomograms",
    })

    config, _ = generate(
        tmp_path,
        crate,
        regions=[cets_models.Region(id="region_1", tomograms=[tomogram("data/tomo.mrc", even_path=URL + "data/even.mrc")])],
        averages=[cets_models.Average(particle_maps=[cets_models.ParticleMap(path=URL + "data/average.mrc")])],
    )

    assert config["datasets"][0]["images"]["by_type"]["image"] == {
        "paths": ["data/even.mrc", "data/average.mrc"]
    }
    assert tracks(config) == {"region_1": ["data/tomo.mrc", "data/even.mrc"]}


def test_datasets_sharing_a_name_are_referred_to_by_id(tmp_path):

    crate = write_crate(
        tmp_path / "minimal",
        {"data/tomo.mrc": "#a"},
        dataset_names={"#a": "Tomograms", "#b": "Tomograms"},
    )

    config, _ = generate(
        tmp_path, crate, regions=[cets_models.Region(id="region_1", tomograms=[tomogram("data/tomo.mrc")])]
    )

    assert config["datasets"][0]["id"] == "#a"
    assert "name" not in config["datasets"][0]


def test_each_region_is_its_own_specimen_track(tmp_path):

    crate = write_crate(tmp_path / "minimal", {"data/a.mrc": "#tomograms", "data/b[1].mrc": "#tomograms"})
    regions = [
        cets_models.Region(id="region_a", tomograms=[tomogram("data/a.mrc")]),
        cets_models.Region(id="region_b", tomograms=[tomogram("data/b[1].mrc", tomogram_id="tomogram_2")]),
    ]

    config, _ = generate(tmp_path, crate, regions=regions)

    # The aliases are glob patterns.
    assert tracks(config) == {"region_a": ["data/a.mrc"], "region_b": ["data/b[[]1].mrc"]}


def test_frames_the_tilt_series_did_not_use_are_not_its_sources(tmp_path):

    crate = write_crate(tmp_path / "minimal", {
        "data/f1.tif": "#frames",
        "data/f2.tif": "#frames",
        "data/ts.st": "#stacks",
    })
    region = cets_models.Region(
        id="region_1",
        movie_stack_collection=movie_stacks("data/f1.tif", "data/f2.tif"),
        tilt_series=[cets_models.TiltSeries(
            id="ts_1", path=URL + "data/ts.st",
            images=[cets_models.TiltImage(id="image_1", movie_stack_id="stack_0")],
        )],
    )

    config, text = generate(tmp_path, crate, regions=[region])

    assert by_type(config) == {"data/f1.tif": "frames", "data/f2.tif": "image", "data/ts.st": "tilt_series"}
    assert "data/f2.tif  (frames not used by the tilt series" in text


def test_tilt_series_without_a_file_still_limits_the_frames_used(tmp_path):

    crate = write_crate(tmp_path / "minimal", {
        "data/f1.tif": "#frames",
        "data/f2.tif": "#frames",
        "data/tomo.mrc": "#tomograms",
    })
    region = cets_models.Region(
        id="region_1",
        movie_stack_collection=movie_stacks("data/f1.tif", "data/f2.tif"),
        tilt_series=[cets_models.TiltSeries(
            id="ts_1", images=[cets_models.TiltImage(id="image_1", movie_stack_id="stack_0")]
        )],
        tomograms=[tomogram("data/tomo.mrc", tilt_series_id="ts_1")],
    )

    config, _ = generate(tmp_path, crate, regions=[region])

    assert by_type(config) == {"data/f1.tif": "frames", "data/f2.tif": "image", "data/tomo.mrc": "tomogram"}


def two_reconstructions(tmp_path, segmented):
    """A region with two tilt series, a tomogram from each, and masks of some."""

    names = [f"data/{kind}_{side}" for kind in ("ts", "tomo", "mask") for side in "ab"]
    crate = write_crate(tmp_path / "minimal", {f"{name}.mrc": "#tomograms" for name in names})
    region = cets_models.Region(
        id="region_1",
        tilt_series=[
            cets_models.TiltSeries(id=f"ts_{side}", path=URL + f"data/ts_{side}.mrc") for side in "ab"
        ],
        tomograms=[
            tomogram(f"data/tomo_{side}.mrc", tomogram_id=f"tomo_{side}", tilt_series_id=f"ts_{side}")
            for side in "ab"
        ],
        annotations=[
            cets_models.SegmentationMask3D(
                id=f"mask_{side}", path=URL + f"data/mask_{side}.mrc", source_tomogram_id=f"tomo_{side}"
            )
            for side in segmented
        ],
    )

    return generate(tmp_path, crate, regions=[region])


def test_the_track_follows_the_segmented_tomogram_and_its_tilt_series(tmp_path):

    config, text = two_reconstructions(tmp_path, segmented="b")

    assert by_type(config) == {
        "data/ts_a.mrc": "image",
        "data/ts_b.mrc": "tilt_series",
        "data/tomo_a.mrc": "image",
        "data/tomo_b.mrc": "tomogram",
        "data/mask_b.mrc": "segmentation",
    }
    assert "# Images without a source link (2):" in text


def test_segmentation_of_a_tomogram_outside_the_track_is_a_plain_image(tmp_path):

    config, text = two_reconstructions(tmp_path, segmented="ab")

    assert by_type(config)["data/mask_a.mrc"] == "segmentation"
    assert by_type(config)["data/mask_b.mrc"] == "image"
    assert "data/mask_b.mrc  (its source tomogram is not in the specimen track)" in text


def test_region_with_nothing_to_start_a_track_has_none(tmp_path):
    """ro-crate-ingest fails on a specimen that holds only plain images."""

    crate = write_crate(tmp_path / "minimal", {"data/even.mrc": "#tomograms"})
    region = cets_models.Region(
        id="region_1",
        tomograms=[cets_models.Tomogram(id="tomogram_1", even_path=URL + "data/even.mrc")],
    )

    config, _ = generate(tmp_path, crate, regions=[region])

    assert list(config) == ["datasets"]


def test_density_map_is_an_annotation_not_an_image(tmp_path):

    crate = write_crate(tmp_path / "minimal", {"data/tomo.mrc": "#tomograms", "data/fit.mrc": "#tomograms"})
    region = cets_models.Region(
        id="region_1",
        tomograms=[tomogram("data/tomo.mrc")],
        annotations=[cets_models.DensityMap(id="fit_1", path=URL + "data/fit.mrc")],
    )

    config, text = generate(tmp_path, crate, regions=[region])

    assert by_type(config) == {"data/tomo.mrc": "tomogram"}
    assert "data/fit.mrc  (a density_map annotation is not an image)" in text


def test_split_tilt_series_outside_a_track_keeps_its_cets_id(tmp_path):

    crate = write_crate(tmp_path / "minimal", {
        "data/ts.st": "#stacks",
        "data/t1.mrc": "#stacks",
        "data/t2.mrc": "#stacks",
    })
    region = cets_models.Region(id="region_1", tilt_series=[
        cets_models.TiltSeries(id="ts_1", path=URL + "data/ts.st"),
        cets_models.TiltSeries(id="ts_2", images=[
            cets_models.TiltImage(id="image_1", path=URL + "data/t1.mrc"),
            cets_models.TiltImage(id="image_2", path=URL + "data/t2.mrc"),
        ]),
    ])

    config, _ = generate(tmp_path, crate, regions=[region])

    assert config["datasets"][0]["images"]["by_type"]["image"] == {
        "groups": [{"label": "ts_2", "paths": ["data/t1.mrc", "data/t2.mrc"]}]
    }


def test_repeated_region_ids_are_rejected(tmp_path):

    crate = write_crate(tmp_path / "minimal", {"data/tomo.mrc": "#tomograms"})
    region = cets_models.Region(id="region_1", tomograms=[tomogram("data/tomo.mrc")])

    with pytest.raises(ValueError, match="region ids must be unique"):
        generate(tmp_path, crate, regions=[region, region])


@pytest.mark.parametrize("path, message", [
    ("https://ftp.ebi.ac.uk/empiar/world_availability/11111/data/tomo.mrc", "refers to EMPIAR-11111"),
    (URL + "data/other.mrc", "No image in the CETS dataset could be assigned"),
])
def test_crate_that_does_not_match_is_rejected(tmp_path, path, message):

    crate = write_crate(tmp_path / "minimal", {"data/tomo.mrc": "#tomograms"})
    region = cets_models.Region(id="region_1", tomograms=[cets_models.Tomogram(id="tomogram_1", path=path)])

    with pytest.raises(ValueError, match=message):
        generate(tmp_path, crate, regions=[region])

    assert not (tmp_path / "config.yaml").exists()
