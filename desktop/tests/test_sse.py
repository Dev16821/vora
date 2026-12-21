from desktop.api_client import parse_sse


def test_single_frame():
    frames = list(parse_sse(["event: intent", 'data: {"intent": "open_app"}', ""]))
    assert frames == [{"event": "intent", "data": '{"intent": "open_app"}'}]


def test_multiline_data_and_default_event():
    frames = list(parse_sse(["data: line one", "data: line two", ""]))
    assert frames == [{"event": "message", "data": "line one\nline two"}]


def test_crlf_and_comments():
    frames = list(parse_sse([": keepalive\r", "event: status\r", 'data: {"stage": "x"}\r', "\r"]))
    assert frames == [{"event": "status", "data": '{"stage": "x"}'}]


def test_trailing_data_without_blank_line():
    assert list(parse_sse(["data: last"])) == [{"event": "message", "data": "last"}]


def test_empty_input():
    assert list(parse_sse([])) == []
    assert list(parse_sse(["", ""])) == []
