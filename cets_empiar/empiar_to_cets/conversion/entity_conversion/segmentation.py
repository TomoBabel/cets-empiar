import cets_data_model.models.models as cets_models
from pathlib import PurePosixPath

from cets_empiar.empiar_to_cets.conversion.entity_conversion.tomogram import image_3d_geometry
from cets_empiar.empiar_to_cets.utils.empiar_utils import empiar_file_url


def create_cets_segmentations(
    accession_id: str,
    specimen_name: str,
    paths: list[str],
    tomogram_id: str | None
) -> list[cets_models.SegmentationMask3D]:
    """Create a segmentation mask for each file, made from the specimen's tomogram."""

    return [
        cets_models.SegmentationMask3D.model_construct(
            id=f"{specimen_name}_segmentation_{index:03d}",
            name=PurePosixPath(path).stem,
            path=empiar_file_url(accession_id, path),
            source_tomogram_id=tomogram_id,
            **image_3d_geometry(accession_id, path)
        )
        for index, path in enumerate(paths)
    ]
