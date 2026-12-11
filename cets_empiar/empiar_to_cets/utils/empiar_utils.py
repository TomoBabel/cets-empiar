import ftplib
import logging
import os
import tempfile
import time
import urllib.error
import urllib.request

from pathlib import Path
from typing import Callable, TypeVar

logger = logging.getLogger(__name__)

EMPIAR_BASE_URL = "https://ftp.ebi.ac.uk/empiar/world_availability/"
# With pauses between them that double from 1 second, up to LONGEST_PAUSE.
CONNECTION_ATTEMPTS = 8
LONGEST_PAUSE = 30

T = TypeVar("T")


def _is_temporary(error: Exception) -> bool:

    if isinstance(error, (FileNotFoundError, PermissionError)):
        return False
    if isinstance(error, urllib.error.HTTPError):
        return error.code >= 500 or error.code == 429
    return isinstance(error, (OSError, EOFError, ftplib.error_temp))


def with_retries(action: Callable[[], T], description: str) -> T:
    """
    Call action, trying again after a pause if the connection fails. The EMPIAR
    server refuses a share of connections at times, so one failure does not mean
    that a file cannot be had.
    """

    for attempt in range(1, CONNECTION_ATTEMPTS + 1):
        try:
            return action()
        except Exception as error:
            if attempt == CONNECTION_ATTEMPTS or not _is_temporary(error):
                raise
            pause = min(2 ** (attempt - 1), LONGEST_PAUSE)
            logger.warning(f"{description} failed ({error}). Trying again in {pause}s.")
            time.sleep(pause)


def _entry_number(accession_id: str) -> str:
    return accession_id.split("-")[1]


def empiar_file_url(accession_id: str, path: str) -> str:
    """
    The URL of a file of an entry. The path is relative to the entry, as in the
    file list of its RO-Crate, e.g. `data/tomograms/a.mrc`.
    """
    return f"{EMPIAR_BASE_URL}{_entry_number(accession_id)}/{path}"


def empiar_ftp_path(accession_id: str, path: str) -> str:
    return f"/empiar/world_availability/{_entry_number(accession_id)}/{path}"


def download_file_from_empiar(
    accession_id: str,
    file_path: str
) -> str:

    url = empiar_file_url(accession_id, file_path)

    file_type = Path(file_path).suffix[1:]
    temp_fd, local_path = tempfile.mkstemp(suffix=f".{file_type}", prefix=f"{file_type}_")

    try:
        os.close(temp_fd)
        with_retries(lambda: urllib.request.urlretrieve(url, local_path), f"Downloading {url}")
        return local_path
    except Exception as e:
        try:
            os.unlink(local_path)
        except OSError:
            pass
        raise Exception(f"Failed to download {url}: {str(e)}") from e
