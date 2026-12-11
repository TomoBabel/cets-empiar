import cets_data_model.models.models as cets_models
import logging
from pathlib import Path
from typing import Any

from cets_empiar.empiar_to_cets.utils.empiar_utils import empiar_file_url, empiar_ftp_path
from cets_empiar.empiar_to_cets.utils.metadata_utils import read_mrc_header
from cets_empiar.empiar_to_cets.conversion.entity_conversion.coordinate_system import COORDINATE_SYSTEMS
from cets_empiar.empiar_to_cets.conversion.entity_conversion.coordinate_transformation import make_coordinate_transformation


logger = logging.getLogger(__name__)


def image_3d_geometry(accession_id: str, path: str) -> dict[str, Any]:
    """
    The size, coordinate systems and voxel size of a 3D image, read from its
    header where it is an MRC file. Returns Image3D fields.
    """

    file_extension = Path(path).suffix.lstrip('.')
    if file_extension != "mrc":
        logger.info(f"Cannot extract some image metadata as file is {file_extension}, not mrc.")
        # TODO: how to handle coordinate systems and transformations in this case?
        return {
            "width": None,
            "height": None,
            "depth": None,
            "coordinate_systems": [],
            "coordinate_transformations": []
        }

    header = read_mrc_header(empiar_ftp_path(accession_id, path))
    width, height, depth = header["dimensions"]

    # assume two coordinate systems
    coordinate_systems = [COORDINATE_SYSTEMS["default_image_voxel"]]
    coordinate_transformations = []
    # Some files, such as label volumes, record no voxel size: the header gives zero.
    if all(size > 0 for size in header["pixel_size"]):
        coordinate_systems.append(COORDINATE_SYSTEMS["physical_sampling_angstrom"])
        coordinate_transformations.append(make_coordinate_transformation(
            type="scale",
            input_cs="default_image_voxel",
            output_cs="physical_sampling_angstrom",
            params=[header["pixel_size"]]
        ))

    return {
        "width": width,
        "height": height,
        "depth": depth,
        "coordinate_systems": coordinate_systems,
        "coordinate_transformations": coordinate_transformations
    }


def create_cets_tomogram(
    accession_id: str,
    specimen_name: str,
    path: str,
    tilt_series_id: str | None
) -> cets_models.Tomogram:

    return cets_models.Tomogram.model_construct(
        id=f"{specimen_name}_tomogram",
        path=empiar_file_url(accession_id, path),
        tilt_series_id=tilt_series_id,
        **image_3d_geometry(accession_id, path)
    )
