# CETS – EMPIAR
For conversion between EBI EMPIAR data and the cryoET standards (CETS) model specification.

## Installation + configuration
With poetry — from the top level of the cloned repository:

    poetry install

There are currently no further configuration steps besides optionally specifying a location for the file cache — this is used for intermediate data (images, metadata files, etc.) and its default location is specified in `settings.py`. It can be changed by entering an alternative location for `default_cache_dir` in a .env file, following the example set in the .env_template file here. All output data and are saved locally within the repository directory, under "output" (see *Output*, below).

## Use
### EMPIAR — CETS
To make a CETS dataset for an EMPIAR entry, give a definition file and the entry's minimal RO-Crate (as made by `ro-crate-ingest minimal`), which lists its files:

    poetry run cets-empiar empiar-to-cets -dp definition_files/empiar/empiar_12104.yaml -crp <path/to/EMPIAR-12104/minimal>

The converter reads each tilt series' `.mdoc` and `.rawtlt` files and the headers of the MRC stacks, tomograms and segmentations from EMPIAR; it does not download the images. The CETS data is saved as a json file under "dataset", and the metadata files are cached (at `default_cache_dir`) for later runs.

#### Definition files
A definition file says which files make up each specimen (a CETS region). [The one for EMPIAR-12104](./definition_files/empiar/empiar_12104.yaml) covers its 14 tilt series in two blocks:

```yaml
accession_id: EMPIAR-12104
specimens:
  - name: Control_TS_{id}
    frames: data/Control/frames/TS_{id}_*.tif
    metadata: data/Control/frames/mdocs_ori/TS_{id}.mdoc
    tilt_series: data/Control/metadata/TS_{id}.st
    tilt_angles: data/Control/metadata/TS_{id}.rawtlt
    tomogram: data/Control/tomograms/TS_{id}_aretomo.mrc
    segmentation: data/Control/labels/TS_{id}.mrc
```

- Paths are written as in the crate's file list. `*` matches within one folder or file name.
- With `{id}` in the name, a block gives one specimen for each value of `{id}` found. Without it, the block is one specimen.
- Every field but `name` is optional, so long as there is at least one image. `frames` and `segmentation` may match several files; `metadata`, `tilt_series`, `tilt_angles` and `tomogram` must match one.
- Every file matching `frames` becomes a movie stack, including any the tilt series did not use. Every movie named by the `.mdoc` must be among them.
- A tilt series is one stack file. One file per tilt is not supported.
- `tilt_angles` is the `.rawtlt` file of the stack: one angle for each section, in order. Each section is matched by its angle to a tilt in the `.mdoc`, which gives its movie, dose and order of acquisition. Use the `.mdoc` of the acquisition, not one with bad tilts removed.
- Without `tilt_angles`, the `ZValue` of the `.mdoc` is taken to be the section of the stack. That only holds for a stack written in the order of acquisition; a warning is given if the stack and the `.mdoc` differ in length.
- Missing files, and files that match a pattern but belong to no specimen, are reported as warnings.

#### Options
| Option | Short | Values | Description | Default |
|--------|-------|-------------|-------------|---------|
| `--definition-path` | `-dp` | — [PATH \| str] | Path to the yaml definition for the entry. [required] | — |
| `--crate-path` | `-crp` | — [PATH \| str] | Directory of the minimal RO-Crate for the entry. [required] | — |
| `--cets-output-dir` | `-cod` | — [PATH \| str] | Output directory for the CETS data. | ./output/CETS |
| `--help` | — | — | Show help. | — |

The default output and cache directories can be set with `default_cets_output_dir` and `default_cache_dir` in a .env file (see .env_template).

### CETS — RO-Crate modification config
To write a modification config for `ro-crate-ingest` (part of bia-integrator) that assigns the images in a CETS dataset and links each to its source through specimen tracks:

    poetry run cets-empiar cets-to-roc-mod -cp <path/to/CETS/dataset.json> -crp <path/to/minimal/ro-crate>

The minimal RO-Crate must be the one for the same entry. The CETS dataset says what each file is, and the crate's file list says which dataset the file is in. Image types are assigned as follows:

| In CETS | Image type in the config |
|---------|--------------------------|
| Movie stack | `frames` |
| Tilt series: one stack file, or one file per tilt grouped into one image | `tilt_series` |
| Tomogram | `tomogram` |
| Segmentation mask, probability map | `segmentation` |
| Particle map, even and odd halves | `image` |

Of the annotations, only segmentations are images: density maps and others with a file are not assigned, and point annotations have no file of their own. Gain and defect files are not assigned either. A file in the crate's Default dataset is moved to the dataset of its source tomogram (`source_tomogram_id`), and is not assigned without one. Files that are not assigned are listed at the top of the generated config.

##### Specimen tracks and source images
Each CETS region becomes a specimen track, named by the region id. `ro-crate-ingest` sets source images from the tracks, so generated labels read, for example, `Specimen_Control_TS_006 tomogram`.

| Image | Source set by `ro-crate-ingest` |
|-------|---------------------------------|
| Tilt series | The frames it was made from, according to CETS (`movie_stack_id`) |
| Tomogram | The tilt series, or its frames if the tilt series has no file |
| Segmentation | The tomogram |

A track holds one tilt series and one tomogram: the tomogram that was segmented (otherwise the first), and the tilt series that tomogram names. Where a link would not match CETS, such as for a second tomogram or for frames the tilt series did not use, the file is written as a plain `image` with no source, and listed at the top of the config.

##### Before applying the config
Specimen tracks require a biosample and a specimen preparation protocol, which CETS does not describe. The config creates placeholders for both: replace each `TODO` under `rembis`, and use the same titles under `specimen_defaults`. `ro-crate-ingest` will apply the placeholders as written, so do not skip this. Protocols, annotation methods and per-specimen biosamples can also be added by hand.

`ro-crate-ingest` reads only the first yaml file, alphabetically, in the entry's `modifier/ro-crate/` folder.

##### Limitations / Notes
- Beware that if frames are separate files, all those of one specimen become a single image later.
- `ro-crate-ingest` takes longer to match files to specimens as the number of regions grows (about 4 seconds for 14 regions, and 90 seconds for 60).

#### Options
| Option | Short | Values | Description | Default |
|--------|-------|-------------|-------------|---------|
| `--cets-path` | `-cp` | — [PATH \| str] | Path to the CETS dataset json file. [required] | — |
| `--crate-path` | `-crp` | — [PATH \| str] | Directory of the minimal RO-Crate. [required] | — |
| `--output-path` | `-o` | — [PATH \| str] | Where to write the config. | ./output/modification_config/\<accession ID\>.yaml |
| `--help` | — | — | Show help. | — |

The default output directory can be changed with `default_modification_config_dir` in a .env file.

### Thumbnails
To generate thumbnails from CETS data:

    poetry run cets-empiar create-thumbnails -cp <path/to/CETS/dataset.json>

where the specified CETS dataset json file has at least one tomogram. If there are point annotations present in the CETS dataset, then they are superimposed on the thumbnail image. 

#### Options details

    --cets-path
    -cp

is used to specify the path to the CETS dataset json file, as in the example just given.

    --cets-output-dir
    -cod

specifies where to save the generated thumbnail. Default is that provided in `Settings`, and this can also be set in a .env file (see the template).

    --thumbnail-size
    -t

can be used to specify the output thumbnail size, in pixels. Input must be two values for [x, y] e.g., for a 512-by-512 output thumbnail, you'd have `512 512`. The default is [256, 256]. The size of the output thumbnail is actually as close as is possible to the input values, using them as an upper limit for the largest dimension, whilst maintaining the aspect ratio of the original image. 

    --projection-method
    -p

is for choosing the method of projection on the z axis of the image. It must be one of `max`, `mean`, or `middle`, to specify a maximum projection, mean projection, or the central slice only, respectively. Note that if `middle` is chosen, then the `limit-projection` option, below, is somewhat functionless.

    --limit-projection
    -lp

can be used to limit the number of slices to project over, according to the above method (with the aforementioned caveat that `middle` means this option becomes irrelevant). It should be expressed as a proportion of the total number of slices, so that the total number of slcies need not be known in advance. The default is 0.5, and minimum and maximum are 0.0 and 1.0.

    --limit-annotation
    -la

is similar to `--limit-projection`, in that you can choose to limit the number of annotation points, based on a proportion of their z coordinate values. And as above, the default is 0.5, and minimum and maximum are 0.0 and 1.0. This option is useful when there are a lot of annotation points, and they swamp the thumbnail image; by limiting their number, you get to see some of the image, too.

#### Options summary
| Option | Short | Values | Description | Default |
|--------|-------|-------------|-------------|---------|
| `--cets-path` | `-cp` | — [PATH \| str] | Path to the CETS dataset json file. [required] | — |
| `--cets-output-dir` | `-cod` | — [PATH \| str] | Output directory for the CETS data. | ./output_data/CETS |
| `--thumbnail-size` | `-t` | — [tuple] | The output size, in pixels (x, y) of the thumbnail. | (256, 256) |
| `--projection-method` | `-p` | mean \| max \| middle [ProjectionMethod] | The type of projection method to use. | max |
| `--limit-projection` | `-lp` | min=0.0 \| max=1.0 [float] | The proportional extent of the z-axis to include in the projection. | 0.5 |
| `--limit-annotation` | `-cp` | min=0.0 \| max=1.0 [float] | The proportional extent of the annotations to include, according to z-axis position. | 0.5 |
| `--help` | — | — | Show help. | — |

## Validation
To validate:

    poetry run cets-empiar validate -cp <path/to/CETS/dataset.json>

again, EMPIAR-12104, once converted to CETS, can be used as an illustrative case. The path to the CETS json file can also be specified with the long form, `--cets-path`. 

## Input
The inputs to the EMPIAR conversion are a definition file and a minimal RO-Crate, described above. The definition format is still developing.

## Output
Output files are stored locally, in the folder "output", subfolders of which are named according to EMPIAR accession ID. Of principal interest is the json file that contains the data according to the CETS specification. The models are defined [here](https://github.com/TomoBabel/cets-data-models), specifically, in this [file](https://github.com/TomoBabel/cets-data-models/blob/main/src/cets_data_model/models/models.py).

Parsed metadata files are also saved, in the cache directory.