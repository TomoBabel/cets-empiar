import cets_data_model.models.models as cets_models
import logging
from pathlib import Path

from cets_empiar.cets_utils import save_cets_model_to_json
from cets_empiar.empiar_to_cets.parsing import file_matching, yaml_parsing
from cets_empiar.empiar_to_cets.utils import metadata_utils
from cets_empiar.empiar_to_cets.conversion.entity_conversion import region
from cets_empiar.minimal_crate import read_minimal_crate


logger = logging.getLogger(__name__)


def convert_empiar_entry_to_cets(
    definition_path: Path,
    crate_path: Path,
    cets_output_dir: Path
):
    """
    Convert an EMPIAR entry to CETS data.

    Args:
        definition_path: Path to the definition YAML file for the EMPIAR entry.
        crate_path: Directory of the minimal RO-Crate for the entry, which
            lists its files.
        cets_output_dir: Path to CETS output json file.
    """

    definition = yaml_parsing.load_empiar_definition(definition_path)
    accession_id = definition.accession_id

    crate = read_minimal_crate(crate_path)
    if crate.accession_id and crate.accession_id != accession_id:
        raise ValueError(
            f"The definition is for {accession_id}, but the RO-Crate is for {crate.accession_id}."
        )

    specimens, problems = file_matching.find_specimens(definition, list(crate.dataset_of_file))
    for problem in problems:
        logger.warning(problem)
    if not specimens:
        raise ValueError("The definition matches no specimen in the RO-Crate's file list.")
    logger.info(f"Found {len(specimens)} specimen(s)")

    cets_regions = []
    for specimen in specimens:
        logger.info(f"Converting {specimen.name}")
        metadata_file = None
        if specimen.metadata:
            metadata_file = metadata_utils.load_mdoc_file(accession_id, specimen.metadata)
        tilt_angles = None
        if specimen.tilt_angles:
            tilt_angles = metadata_utils.load_rawtlt_file(accession_id, specimen.tilt_angles)

        cets_regions.append(
            region.create_cets_region(accession_id, specimen, metadata_file, tilt_angles)
        )

    cets_dataset = cets_models.Dataset.model_construct(
        name=accession_id,
        regions=cets_regions
    )
    cets_dataset = cets_models.Dataset.model_validate(cets_dataset.model_dump())
    save_cets_model_to_json(accession_id, cets_dataset, cets_output_dir)
