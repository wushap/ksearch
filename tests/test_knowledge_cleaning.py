from unittest.mock import MagicMock

from ksearch.knowledge.cleaning import KnowledgeContentCleaner


def test_knowledge_content_cleaner_preserves_original_on_empty_response():
    client = MagicMock()
    client.chat.return_value = "   "
    cleaner = KnowledgeContentCleaner(client)

    result = cleaner.clean("# Title\n\nUseful fact.")

    assert result == "# Title\n\nUseful fact."


def test_knowledge_content_cleaner_calls_chat_with_cleaning_prompt():
    client = MagicMock()
    client.chat.return_value = "# Clean\n\nUseful fact."
    cleaner = KnowledgeContentCleaner(client)

    result = cleaner.clean("# Raw\n\nCookie notice\n\nUseful fact.")

    assert result == "# Clean\n\nUseful fact."
    call_args = client.chat.call_args
    messages = call_args.args[0]
    assert "knowledge base" in messages[0]["content"]
    assert "Cookie notice" in messages[1]["content"]
    assert call_args.kwargs["temperature"] == 0.0
