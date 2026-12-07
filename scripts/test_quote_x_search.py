import os
import unittest
from unittest.mock import patch, Mock

import quote_x_posts as quote


class QuoteXSearchTests(unittest.TestCase):
    def test_api_reason_masks_token_and_url(self):
        response = Mock(ok=False, status_code=403)
        response.json.return_value = {"title": "Forbidden", "detail": "Policy: hidden-token\nhttps://api.x.com/s?q=secret"}
        with self.assertRaisesRegex(quote.XSearchError, r"403: Forbidden") as cm:
            quote._check_x_response(response, "hidden-token")
        self.assertIn("[redacted]", str(cm.exception))
        self.assertNotIn("q=secret", str(cm.exception))
        self.assertNotIn("\n", str(cm.exception))

    def test_diagnostic_never_saves_or_posts_even_when_broad_fails(self):
        with patch.dict(os.environ, {"KN_QUOTE_SEARCH_ONLY": "true", "X_BEARER_TOKEN": "fixture"}), \
             patch.object(quote, "_run_query", side_effect=[[], quote.XSearchError("HTTP 403: Forbidden")]) as search, \
             patch.object(quote, "save_state") as save, patch.object(quote, "process_posts") as post:
            with self.assertRaisesRegex(quote.XSearchError, "záložní: HTTP 403"):
                quote.main()
        self.assertEqual(search.call_count, 2)
        save.assert_not_called()
        post.assert_not_called()

    def test_primary_review_is_saved_after_broad_403(self):
        state = {"used": [], "reviewed": {}}
        posts = [{"id": "123", "evaluated": True, "relevant": False, "score": 2}]
        with patch.dict(os.environ, {"KN_QUOTE_SEARCH_ONLY": "false", "BUFFER_API_KEY": "fixture", "GEMINI_API_KEY": ""}), \
             patch.object(quote, "load_state", return_value=state), \
             patch.object(quote, "search_x", side_effect=[posts, quote.XSearchError("HTTP 403")]), \
             patch.object(quote, "score_relevance", return_value=[]), \
             patch.object(quote, "save_state") as save, patch.object(quote, "process_posts") as post:
            with self.assertRaisesRegex(quote.XSearchError, "Primární hodnocení uloženo"):
                quote.main()
        self.assertEqual(save.call_args.args[0]["reviewed"]["123"]["score"], 2)
        self.assertEqual(state["used"], [])
        post.assert_not_called()

    def test_broad_query_never_repeated_if_already_used(self):
        state = {"used": [], "reviewed": {}}
        posts = quote.SearchBatch([{"id": "123", "evaluated": True, "score": 1}], from_broad=True)
        with patch.dict(os.environ, {"KN_QUOTE_SEARCH_ONLY": "false", "BUFFER_API_KEY": "fixture", "GEMINI_API_KEY": ""}), \
             patch.object(quote, "load_state", return_value=state), \
             patch.object(quote, "search_x", return_value=posts) as search, \
             patch.object(quote, "score_relevance", return_value=[]), \
             patch.object(quote, "save_state") as save, patch.object(quote, "process_posts") as post:
            quote.main()
        search.assert_called_once()
        save.assert_called_once()
        post.assert_not_called()

    def test_primary_happy_path_keeps_existing_posting_path(self):
        state = {"used": [], "reviewed": {}}
        posts = quote.SearchBatch([{"id": "123", "evaluated": True, "relevant": True, "score": 8}], from_broad=False)
        with patch.dict(os.environ, {"KN_QUOTE_SEARCH_ONLY": "false", "BUFFER_API_KEY": "fixture", "GEMINI_API_KEY": ""}), \
             patch.object(quote, "load_state", return_value=state), \
             patch.object(quote, "search_x", return_value=posts) as search, \
             patch.object(quote, "score_relevance", return_value=posts), \
             patch.object(quote, "save_state"), patch.object(quote, "process_posts") as post:
            quote.main()
        search.assert_called_once()
        post.assert_called_once_with(posts, "fixture", state)


if __name__ == "__main__":
    unittest.main()
