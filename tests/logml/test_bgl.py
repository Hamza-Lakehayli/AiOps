import pytest

from logml.bgl import parse_bgl_line

HEADER = b" 100 2005.06.03 R02 2005-06-03-15.42.50.363779 R02 RAS KERNEL INFO"


def test_alert_marker_never_changes_event():
    normal, absent = parse_bgl_line(b"-" + HEADER + b" message\n", 1)
    alert, label = parse_bgl_line(b"TAG" + HEADER + b" message\n", 1)
    assert normal == alert
    assert absent is None
    assert label == ("bgl:1", 100, "R02", "TAG")


def test_message_is_optional():
    assert parse_bgl_line(b"-" + HEADER + b"\n", 1)[0][-1] == ""


def test_invalid_header_is_rejected():
    with pytest.raises(ValueError, match="short_header"):
        parse_bgl_line(b"not a row", 1)
