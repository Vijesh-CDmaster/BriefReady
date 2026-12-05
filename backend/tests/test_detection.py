"""Rule-only project-type detection tests."""

from __future__ import annotations

from app.models import ProjectType
from app.modules.projects.detection import detect_project_type


def test_book_request_is_detected() -> None:
    result = detect_project_type(
        "I have a 12 chapter manuscript about my childhood and I need an editor, "
        "typesetting and a Kindle ebook export."
    )
    assert result.project_type is ProjectType.BOOK
    assert result.project_mode == "book"


def test_brand_request_is_detected() -> None:
    result = detect_project_type(
        "We need a logo, a full visual identity, a colour palette and a style guide "
        "for our new packaging."
    )
    assert result.project_type is ProjectType.BRAND


def test_ai_project_is_detected() -> None:
    result = detect_project_type(
        "Build a classifier for support tickets. We have a dataset of 20k labelled "
        "examples and need fine-tuning plus model evaluation with an accuracy target."
    )
    assert result.project_type is ProjectType.AI_ML


def test_website_and_ecommerce_are_distinguished() -> None:
    website = detect_project_type("A simple brochure website with five pages and a contact form.")
    assert website.project_type is ProjectType.WEBSITE

    shop = detect_project_type(
        "An online store with a cart, checkout, product catalogue and Stripe payments."
    )
    assert shop.project_type is ProjectType.ECOMMERCE


def test_unknown_text_falls_back_to_general_with_zero_confidence() -> None:
    result = detect_project_type("hello there")
    assert result.project_type is ProjectType.GENERAL
    assert result.confidence == 0.0
    assert result.matched_signals == ()


def test_detection_is_stable_for_identical_input() -> None:
    text = "Landing page with a signup form and analytics."
    assert detect_project_type(text) == detect_project_type(text)
