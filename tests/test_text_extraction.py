"""Extraction of the newest assistant response from copied page text."""
from devoperator.textutil import (detect_capacity, extract_last_response,
                                  message_present, parse_freebuff_allowance)

FB_PAGE = """M
Code
Chat
Staging Startup Credential Check Correction
New chat
Daily hours 2:17
Wallet 20 hrs
Projects
AI Development Operator
Session remaining 28:17
Earlier messages
Wednesday 12:18 AM
Please fix the readiness probe now.

Run
cd /tmp && python probe.py

Read
app/main.py

Now I will write the isolated readiness monitor module.

Working

Build
Plan
Mission
Skills

DeepSeek V4.1 Flash Efficient
Local
"""


def test_extracts_response_after_the_prompt():
    text = extract_last_response(FB_PAGE, "Please fix the readiness probe now.")
    assert "readiness monitor module" in text
    assert "Please fix the readiness probe now" not in text
    assert "Build" not in text.split("Working")[0]


def test_ui_tail_is_removed():
    text = extract_last_response(FB_PAGE, "Please fix the readiness probe now.")
    for marker in ("Build\nPlan", "DeepSeek V4.1", "Local", "Session remaining"):
        assert marker not in text


def test_empty_anchor_returns_nothing():
    assert extract_last_response(FB_PAGE, "") == ""


def test_unknown_anchor_returns_nothing():
    assert extract_last_response(FB_PAGE, "this text was never in the page") == ""


def test_partial_visible_prompt_still_matches():
    page = FB_PAGE.replace("Please fix the readiness probe now.",
                           "Please fix the readiness probe now and also check the docker")
    text = extract_last_response(page, "Please fix the readiness probe now and also check the docker container status")
    assert "readiness monitor module" in text


def test_allowance_is_read_from_sidebar_text():
    daily, session = parse_freebuff_allowance(FB_PAGE)
    assert daily == "2:17"
    assert session == "28:17"


def test_capacity_markers():
    assert detect_capacity("You've reached the maximum length for this conversation.")
    assert detect_capacity("شما به حداکثر طول مکالمه رسیده‌اید")
    assert not detect_capacity(FB_PAGE)


def test_message_present_is_whitespace_tolerant():
    assert message_present(FB_PAGE, "Please fix the\nreadiness probe now.")
    assert not message_present(FB_PAGE, "something else entirely")


def test_persian_response_is_preserved():
    page = "می‌خواهم یک آزمون بنویسی.\n\n" + "پاسخ: فایل تست ساخته شد.\n" * 3 + "\nBuild\nPlan\nMission\nSkills"
    text = extract_last_response(page, "می‌خواهم یک آزمون بنویسی.")
    assert text.startswith("پاسخ:")
    assert "Build" not in text
