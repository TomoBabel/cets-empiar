import urllib.error

import pytest
from unittest.mock import patch

from cets_empiar.empiar_to_cets.utils.empiar_utils import CONNECTION_ATTEMPTS, with_retries


REFUSED = urllib.error.URLError(ConnectionRefusedError(61, "Connection refused"))
NOT_FOUND = urllib.error.HTTPError("https://example.org/a", 404, "Not Found", None, None)


def failing(*errors):
    """An action raising each error in turn, then succeeding, and a count of its calls."""

    calls = []

    def action():
        calls.append(None)
        if len(calls) <= len(errors):
            raise errors[len(calls) - 1]
        return "done"

    return action, calls


@pytest.fixture(autouse=True)
def no_waiting():
    with patch("cets_empiar.empiar_to_cets.utils.empiar_utils.time.sleep") as sleep:
        yield sleep


def test_refused_connections_are_tried_again(no_waiting):

    action, calls = failing(REFUSED, REFUSED)

    assert with_retries(action, "Downloading") == "done"
    assert len(calls) == 3
    assert [call.args[0] for call in no_waiting.call_args_list] == [1, 2]


@pytest.mark.parametrize("error", [NOT_FOUND, FileNotFoundError("no such file")])
def test_a_missing_file_is_not_tried_again(error):

    action, calls = failing(error)

    with pytest.raises(type(error)):
        with_retries(action, "Downloading")
    assert len(calls) == 1


def test_gives_up_in_the_end():

    action, calls = failing(*[REFUSED] * CONNECTION_ATTEMPTS)

    with pytest.raises(urllib.error.URLError):
        with_retries(action, "Downloading")
    assert len(calls) == CONNECTION_ATTEMPTS
