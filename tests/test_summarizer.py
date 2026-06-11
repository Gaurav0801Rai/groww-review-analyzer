import pytest
import json
from unittest.mock import MagicMock, patch
from pulse.ingestion.models import Review
from pulse.pipeline.summarizer import ThemeSummarizer, compile_reviews_xml

def test_compile_reviews_xml():
    reviews = [
        Review(text="Excellent service.", rating=5),
        Review(text="Very bad experience with this app because of bugs.", rating=1)
    ]
    
    xml_output = compile_reviews_xml(reviews, max_chars=10)
    
    assert "<reviews>" in xml_output
    assert "</reviews>" in xml_output
    assert 'rating="5"' in xml_output
    assert 'rating="1"' in xml_output
    # check truncation (10 chars limit)
    assert "Excellent " in xml_output
    assert "Excellent service" not in xml_output

@patch("pulse.pipeline.summarizer.OpenAI")
def test_summarize_cluster_success(mock_openai_class):
    # Mocking OpenAI Chat Completions API response
    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    
    mock_choice = MagicMock()
    mock_choice.message.content = json.dumps({
        "theme_name": "App performance & bugs",
        "summary": "Users report crashes during trading sessions.",
        "quotes": ["The app freezes exactly when the market opens"],
        "action_ideas": [
            {"title": "Stabilize performance", "detail": "Fix peak hour crashes."}
        ]
    })
    mock_client.chat.completions.create.return_value.choices = [mock_choice]
    
    summarizer = ThemeSummarizer(api_key="mock_key")
    
    reviews = [
        Review(text="The app freezes exactly when the market opens, very frustrating.", rating=1),
        Review(text="Another normal review message.", rating=4)
    ]
    
    result = summarizer.summarize_cluster(reviews, spacing_seconds=0)
    
    assert result is not None
    assert result["theme_name"] == "App performance & bugs"
    assert result["summary"] == "Users report crashes during trading sessions."
    assert len(result["quotes"]) == 1
    assert result["quotes"][0] == "The app freezes exactly when the market opens"
    assert len(result["action_ideas"]) == 1

@patch("pulse.pipeline.summarizer.OpenAI")
def test_summarize_cluster_retry_success(mock_openai_class):
    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    
    # First call returns an invalid quote (hallucinated "instantly")
    mock_choice_1 = MagicMock()
    mock_choice_1.message.content = json.dumps({
        "theme_name": "App performance & bugs",
        "summary": "Users report crashes.",
        "quotes": ["The app freezes instantly when the market opens"],
        "action_ideas": []
    })
    
    # Second call (retry) returns the corrected valid quote
    mock_choice_2 = MagicMock()
    mock_choice_2.message.content = json.dumps({
        "theme_name": "App performance & bugs",
        "summary": "Users report crashes.",
        "quotes": ["The app freezes exactly when the market opens"],
        "action_ideas": []
    })
    
    mock_client.chat.completions.create.return_value.choices = [mock_choice_1]
    
    summarizer = ThemeSummarizer(api_key="mock_key")
    
    reviews = [
        Review(text="The app freezes exactly when the market opens, very frustrating.", rating=1)
    ]
    
    # Triggering retry: we modify side_effect to return choice 1 then choice 2
    mock_client.chat.completions.create.side_effect = [
        MagicMock(choices=[mock_choice_1]),
        MagicMock(choices=[mock_choice_2])
    ]
    
    result = summarizer.summarize_cluster(reviews, spacing_seconds=0)
    
    assert result is not None
    # Verifying it successfully retried and grabbed the valid quote
    assert result["quotes"] == ["The app freezes exactly when the market opens"]
    # Verify client was called twice
    assert mock_client.chat.completions.create.call_count == 2

@patch("pulse.pipeline.summarizer.OpenAI")
def test_summarize_cluster_retry_failure_omit(mock_openai_class):
    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    
    # Both calls return invalid quotes
    mock_choice_1 = MagicMock()
    mock_choice_1.message.content = json.dumps({
        "theme_name": "App performance",
        "summary": "Crashes.",
        "quotes": ["Hallucinated quote here"],
        "action_ideas": []
    })
    
    mock_client.chat.completions.create.side_effect = [
        MagicMock(choices=[mock_choice_1]),
        MagicMock(choices=[mock_choice_1])
    ]
    
    summarizer = ThemeSummarizer(api_key="mock_key")
    reviews = [Review(text="The app freezes exactly when the market opens.", rating=1)]
    
    result = summarizer.summarize_cluster(reviews, spacing_seconds=0)
    
    # Since all quotes failed in both attempts and no valid quotes remained, the theme must be omitted (returns None)
    assert result is None
