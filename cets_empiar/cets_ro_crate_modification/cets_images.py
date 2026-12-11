import cets_data_model.models.models as cets_models
from collections import Counter
from dataclasses import dataclass


SEGMENTATION_ANNOTATIONS = (
    cets_models.SegmentationMask2D,
    cets_models.SegmentationMask3D,
    cets_models.ProbabilityMap2D,
    cets_models.ProbabilityMap3D,
)


@dataclass(frozen=True)
class CetsImage:
    """
    One image in a CETS dataset, held in one file or several.

    image_type is one of the `images.by_type` keys of a ro-crate-ingest
    modification config.
    """

    paths: tuple[str, ...]
    image_type: str
    cets_id: str | None = None
    region_id: str | None = None
    source_ids: tuple[str, ...] = ()
    """
    Ids of what the image was made from: movie stacks for a tilt series, the
    tilt series for a tomogram, the tomogram for a segmentation.
    """
    source_stack_ids: tuple[str, ...] = ()
    """For a tomogram, the movie stacks its tilt series was made from."""
    source_tomogram_path: str | None = None


@dataclass(frozen=True)
class FileNote:
    """A file named in the CETS dataset, and something to tell the curator about it."""

    path: str
    reason: str


def _movie_stacks_of(
    tilt_series: cets_models.TiltSeries,
    collection: cets_models.MovieStackCollection | None,
) -> tuple[str, ...]:
    """Ids of the movie stacks a tilt series was made from, if CETS says."""

    stack_ids = dict.fromkeys(
        image.movie_stack_id for image in tilt_series.images or [] if image.movie_stack_id
    )
    if not stack_ids and tilt_series.movie_stack_series_id and collection:
        stack_ids = dict.fromkeys(
            stack.id
            for series in collection.movie_stacks or []
            if series.id == tilt_series.movie_stack_series_id
            for stack in series.stacks or []
        )
    return tuple(stack_ids)


def find_cets_images(
    dataset: cets_models.Dataset,
) -> tuple[list[CetsImage], list[FileNote]]:
    """
    Return the images of a CETS dataset, and the files deliberately left out.

    Of the annotations, only segmentations are images. Others with a file of
    their own are reported as left out.
    """

    region_counts = Counter(region.id for region in dataset.regions or [])
    duplicates = [region_id for region_id, count in region_counts.items() if count > 1]
    if duplicates:
        raise ValueError(f"CETS region ids must be unique, but these are repeated: {duplicates}")

    images: list[CetsImage] = []
    left_out: list[FileNote] = []

    def add_single(path: str | None, image_type: str, **kwargs):
        if path:
            images.append(CetsImage((path,), image_type, **kwargs))

    def add_series(
        stack_path: str | None,
        member_paths: list[str | None],
        image_type: str,
        **kwargs,
    ):
        """Add an image held either in one stack file or in one file per member."""
        members = tuple(dict.fromkeys(path for path in member_paths if path))
        if stack_path:
            add_single(stack_path, image_type, **kwargs)
            left_out.extend(
                FileNote(path, f"its {image_type} is already given by a stack file")
                for path in members
                if path != stack_path
            )
        elif members:
            images.append(CetsImage(members, image_type, **kwargs))

    def add_half_maps(entity: cets_models.TiltSeries | cets_models.Tomogram, region_id: str):
        # Plain images: a specimen track holds only one image of each type.
        add_single(entity.even_path, "image", region_id=region_id)
        add_single(entity.odd_path, "image", region_id=region_id)

    for region in dataset.regions or []:
        collection = region.movie_stack_collection
        if collection:
            for reference, description in (
                (collection.gain_file, "a gain reference"),
                (collection.defect_file, "a defect file"),
            ):
                if reference and reference.path:
                    left_out.append(FileNote(reference.path, f"{description} is not treated as an image"))

            for series in collection.movie_stacks or []:
                for stack in series.stacks or []:
                    add_series(
                        stack.path,
                        [frame.path for frame in stack.images or []],
                        "frames",
                        cets_id=stack.id,
                        region_id=region.id,
                    )

        stacks_of_series = {
            tilt_series.id: _movie_stacks_of(tilt_series, collection)
            for tilt_series in region.tilt_series or []
        }
        for tilt_series in region.tilt_series or []:
            add_series(
                tilt_series.path,
                [image.path for image in tilt_series.images or []],
                "tilt_series",
                cets_id=tilt_series.id,
                region_id=region.id,
                source_ids=stacks_of_series[tilt_series.id],
            )
            add_half_maps(tilt_series, region.id)

        tomogram_paths: dict[str, str] = {}
        for tomogram in region.tomograms or []:
            add_single(
                tomogram.path,
                "tomogram",
                cets_id=tomogram.id,
                region_id=region.id,
                source_ids=(tomogram.tilt_series_id,) if tomogram.tilt_series_id else (),
                source_stack_ids=stacks_of_series.get(tomogram.tilt_series_id, ()),
            )
            add_half_maps(tomogram, region.id)
            if tomogram.path:
                tomogram_paths[tomogram.id] = tomogram.path

        for annotation in region.annotations or []:
            if not isinstance(annotation, SEGMENTATION_ANNOTATIONS):
                if path := getattr(annotation, "path", None):
                    reason = f"a {annotation.annotation_type} annotation is not an image"
                    left_out.append(FileNote(path, reason))
                continue
            source_id = annotation.source_tomogram_id
            add_single(
                annotation.path,
                "segmentation",
                cets_id=annotation.id,
                region_id=region.id,
                source_ids=(source_id,) if source_id else (),
                source_tomogram_path=tomogram_paths.get(source_id),
            )

    for average in dataset.averages or []:
        for particle_map in average.particle_maps or []:
            add_single(particle_map.path, "image")

    return images, left_out
