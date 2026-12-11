import pytest
from unittest.mock import patch

from cets_empiar.empiar_to_cets.parsing.metadata_parsing import parse_rawtlt_file
from cets_empiar.empiar_to_cets.utils.metadata_utils import load_rawtlt_file


METADATA_UTILS = "cets_empiar.empiar_to_cets.utils.metadata_utils"


def write(path, text):
    path.write_text(text)
    return str(path)


def test_angles_are_read_in_the_order_of_the_file(tmp_path):

    path = write(tmp_path / "a.rawtlt", " -60.00\n -58.00\n   0.01\n  58.00\n\n")

    assert parse_rawtlt_file(path) == [-60.0, -58.0, 0.01, 58.0]


@pytest.mark.parametrize("text", ["-60.0\n\n-56.0\n", "-60.0\nangle\n-56.0\n"])
def test_a_line_without_an_angle_is_not_skipped(tmp_path, text):

    with pytest.raises(ValueError, match="Line 2"):
        parse_rawtlt_file(write(tmp_path / "a.rawtlt", text))


def test_a_file_is_downloaded_once_and_then_read_from_the_cache(tmp_path):

    cached = tmp_path / "cached.json"
    downloaded = tmp_path / "downloaded.rawtlt"

    def download(accession_id, file_path):
        return write(downloaded, "-2.0\n0.0\n2.0\n")

    with patch(f"{METADATA_UTILS}.make_local_data_path", return_value=cached), \
         patch(f"{METADATA_UTILS}.download_file_from_empiar", side_effect=download) as download_mock:
        first = load_rawtlt_file("EMPIAR-99999", "data/metadata/a.rawtlt")
        second = load_rawtlt_file("EMPIAR-99999", "data/metadata/a.rawtlt")

    assert first == second == [-2.0, 0.0, 2.0]
    download_mock.assert_called_once_with("EMPIAR-99999", "data/metadata/a.rawtlt")
    assert not downloaded.exists()
