import cets_data_model.models.models as cets_models
import logging
from pathlib import PurePosixPath

from cets_empiar.empiar_to_cets.parsing import metadata_parsing
from cets_empiar.empiar_to_cets.parsing.file_matching import SpecimenFiles
from cets_empiar.empiar_to_cets.utils.empiar_utils import empiar_file_url, empiar_ftp_path
from cets_empiar.empiar_to_cets.utils.metadata_utils import read_mrc_header


logger = logging.getLogger(__name__)


# Stack files that start with an MRC header.
MRC_STACK_SUFFIXES = (".st", ".mrc", ".mrcs", ".ali")
# How far, in degrees, a stack angle may be from the angle of its mdoc tilt.
ANGLE_TOLERANCE = 0.5


def create_cets_tilt_and_movie_families(
    accession_id: str,
    specimen: SpecimenFiles,
    metadata: metadata_parsing.MdocFile | None,
    tilt_angles: list[float] | None = None
) -> tuple[cets_models.MovieStackCollection | None, cets_models.TiltSeries | None]:
    """
    Create the movie stacks and tilt series of a specimen.

    Every movie file of the specimen becomes a movie stack, including any that
    the tilt series did not use. The mdoc, if there is one, gives their
    metadata.

    The tilt series has a tilt image for each section of its stack. With tilt
    angles (from a .rawtlt file), these give the sections, and each is matched by
    angle to the mdoc for its movie, dose and acquisition order. Without them,
    the mdoc's ZValue is taken to be the section, which only holds for a stack
    written in the order of acquisition.
    """

    sections = metadata.z_sections if metadata else []
    sections_by_movie = {
        metadata_parsing.frame_file_name(section.sub_frame_path): section
        for section in sections
        if section.sub_frame_path
    }

    movie_stacks = []
    stack_ids_by_movie = {}
    for index, path in enumerate(specimen.frames):
        movie = PurePosixPath(path).name
        section = sections_by_movie.get(movie)
        stack_id = f"{specimen.name}_movie_stack_{index:03d}"
        stack_ids_by_movie[movie] = stack_id
        movie_stacks.append(cets_models.MovieStack.model_construct(
            id=stack_id,
            path=empiar_file_url(accession_id, path),
            images=_create_movie_frames(section, metadata.image_size) if section else []
        ))

    unmatched = sorted(sections_by_movie.keys() - stack_ids_by_movie.keys())
    if specimen.frames and unmatched:
        raise ValueError(
            f"{specimen.name}: the mdoc names {len(unmatched)} movie file(s) that the frames "
            f"pattern does not match, e.g. {unmatched[:3]}"
        )

    stack_size = None
    if sections or tilt_angles:
        stack_size = _stack_size(accession_id, specimen.tilt_series)

    if tilt_angles is None:
        if stack_size and stack_size[2] != len(sections):
            logger.warning(
                f"{specimen.name}: the tilt series has {stack_size[2]} sections but the mdoc lists "
                f"{len(sections)} tilts, so its section numbers are unreliable"
            )
        tilts = [(section.z_value, section.tilt_angle, section) for section in sections]
    else:
        if stack_size and stack_size[2] != len(tilt_angles):
            raise ValueError(
                f"{specimen.name}: {specimen.tilt_angles} has {len(tilt_angles)} angles, but the "
                f"tilt series has {stack_size[2]} sections"
            )
        matched = _match_sections_to_angles(specimen.name, tilt_angles, sections)
        tilts = list(zip(range(len(tilt_angles)), tilt_angles, matched))

    # The stack's own size where known, else the one the mdoc gives.
    dimensions = stack_size[:2] if stack_size else (metadata.image_size if metadata else None)

    tilt_images = []
    for index, angle, section in tilts:
        movie = None
        if section and section.sub_frame_path:
            movie = metadata_parsing.frame_file_name(section.sub_frame_path)
        tilt_images.append(_create_tilt_image(
            specimen.name, index, angle, section, dimensions, stack_ids_by_movie.get(movie)
        ))

    movie_stack_series_id = f"{specimen.name}_movie_stack_series" if movie_stacks else None
    movie_stack_collection = None
    if movie_stacks:
        movie_stack_collection = cets_models.MovieStackCollection.model_construct(
            movie_stacks=[cets_models.MovieStackSeries.model_construct(
                id=movie_stack_series_id,
                stacks=movie_stacks
            )]
        )

    tilt_series = None
    if specimen.tilt_series or tilt_images:
        tilt_series = cets_models.TiltSeries.model_construct(
            id=f"{specimen.name}_tilt_series",
            path=empiar_file_url(accession_id, specimen.tilt_series) if specimen.tilt_series else None,
            images=tilt_images,
            movie_stack_series_id=movie_stack_series_id
        )

    return movie_stack_collection, tilt_series


def _stack_size(accession_id: str, path: str | None) -> tuple[int, int, int] | None:
    """Width, height and number of sections of a stack, from its header."""

    if not path or PurePosixPath(path).suffix not in MRC_STACK_SUFFIXES:
        return None
    return tuple(read_mrc_header(empiar_ftp_path(accession_id, path))["dimensions"])


def _match_sections_to_angles(
    specimen_name: str,
    angles: list[float],
    sections: list[metadata_parsing.ZValueSection]
) -> list[metadata_parsing.ZValueSection | None]:
    """The mdoc tilt for each angle: the closest in angle, each used only once."""

    unused = [section for section in sections if section.tilt_angle is not None]
    matched = []
    for angle in angles:
        closest = min(unused, key=lambda section: abs(section.tilt_angle - angle), default=None)
        if closest and abs(closest.tilt_angle - angle) <= ANGLE_TOLERANCE:
            unused.remove(closest)
        else:
            closest = None
        matched.append(closest)

    missing = [angle for angle, section in zip(angles, matched) if section is None]
    if sections and missing:
        logger.warning(
            f"{specimen_name}: the mdoc has no tilt for {len(missing)} section(s) of the tilt "
            f"series, at {missing[:5]} degrees"
        )

    repeated = [
        section for section in unused
        if any(abs(section.tilt_angle - angle) <= ANGLE_TOLERANCE for angle in angles)
    ]
    if repeated:
        logger.warning(
            f"{specimen_name}: {len(repeated)} mdoc tilt(s) repeat the angle of another; "
            "the closest was used for each section"
        )
    if len(unused) > len(repeated):
        logger.info(
            f"{specimen_name}: {len(unused) - len(repeated)} mdoc tilt(s) are not in the tilt series"
        )

    return matched


def _dose_before_and_per_frame(
    z_section: metadata_parsing.ZValueSection
) -> tuple[float, float, float] | None:
    """Prior dose, dose per frame and number of frames, if the mdoc gives them."""

    if z_section.prior_record_dose is None or not z_section.frame_doses_and_number:
        return None
    dose_per_frame, number = z_section.frame_doses_and_number[:2]
    return z_section.prior_record_dose, dose_per_frame, number


def _create_movie_frames(
    z_section: metadata_parsing.ZValueSection,
    image_dimensions: list[int] | None
) -> list[cets_models.MovieFrame]:
    """Create MovieFrame objects for all frames in a movie stack."""

    doses = _dose_before_and_per_frame(z_section)
    movie_frames = []

    for f in range(z_section.num_sub_frames or 0):
        # Dose accumulated up to and including this frame, counting what was
        # given before this tilt (including any scout or focus images).
        accumulated_dose = doses[0] + doses[1] * (f + 1) if doses else None

        # TODO: allow for individual frame paths if available
        movie_frames.append(cets_models.MovieFrame.model_construct(
            section=f,
            nominal_tilt_angle=z_section.tilt_angle,
            accumulated_dose=accumulated_dose,
            width=image_dimensions[0] if image_dimensions else None,
            height=image_dimensions[1] if image_dimensions else None
        ))

    return movie_frames


def _create_tilt_image(
    specimen_name: str,
    index: int,
    tilt_angle: float | None,
    z_section: metadata_parsing.ZValueSection | None,
    image_dimensions: tuple[int, int] | list[int] | None,
    movie_stack_id: str | None
) -> cets_models.TiltImage:
    """Create the TiltImage object for one section of the stack."""

    doses = _dose_before_and_per_frame(z_section) if z_section else None

    return cets_models.TiltImage.model_construct(
        id=f"{specimen_name}_tilt_image_{index:03d}",
        movie_stack_id=movie_stack_id,
        acquisition_order=z_section.z_value if z_section else None,
        section=index,
        nominal_tilt_angle=tilt_angle,
        accumulated_dose=doses[0] + doses[1] * doses[2] if doses else None,
        width=image_dimensions[0] if image_dimensions else None,
        height=image_dimensions[1] if image_dimensions else None
    )
