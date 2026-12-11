import cets_data_model.models.models as cets_models
import logging

from cets_empiar.empiar_to_cets.conversion.entity_conversion import (
    segmentation,
    tilt_series_and_movie,
    tomogram
)
from cets_empiar.empiar_to_cets.parsing import metadata_parsing
from cets_empiar.empiar_to_cets.parsing.file_matching import SpecimenFiles


logger = logging.getLogger(__name__)


def create_cets_region(
    accession_id: str,
    specimen: SpecimenFiles,
    metadata_file: metadata_parsing.MdocFile | None,
    tilt_angles: list[float] | None = None
) -> cets_models.Region:

    cets_movie_stack_collection, cets_tilt_series = tilt_series_and_movie.create_cets_tilt_and_movie_families(
        accession_id,
        specimen,
        metadata_file,
        tilt_angles
    )

    cets_tomogram = None
    if specimen.tomogram:
        cets_tomogram = tomogram.create_cets_tomogram(
            accession_id,
            specimen.name,
            specimen.tomogram,
            cets_tilt_series.id if cets_tilt_series else None
        )

    cets_segmentations = segmentation.create_cets_segmentations(
        accession_id,
        specimen.name,
        specimen.segmentation,
        cets_tomogram.id if cets_tomogram else None
    )

    # TODO: other annotations (and alignments?) once coorinate systems and transformations are finalised

    return cets_models.Region.model_construct(
        id=specimen.name,
        movie_stack_collection=cets_movie_stack_collection,
        tilt_series=[cets_tilt_series] if cets_tilt_series else [],
        tomograms=[cets_tomogram] if cets_tomogram else [],
        annotations=cets_segmentations
    )
