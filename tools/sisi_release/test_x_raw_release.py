"""Entry-point adapter tests; mock all GETs, writes, mutation and receipt."""
import contextlib
import io
import hashlib
import unittest
from unittest.mock import Mock, patch
import requests

from publish_release import publisher, PAGES_RETRY_DELAYS

CARD = b"\xff\xd8mock-exact-card\xff\xd9"
DAY = "2026-12-24"
PAGES = f"https://kosmonovinky.cz/assets/cards/reviewed/{DAY}-{hashlib.sha256(CARD).hexdigest()}.jpg"
TARGET = "https://kosmonovinky.cz/clanky/mock.html"
PAYLOAD = {"text": "Test.", "article_url": TARGET, "tracked_url": TARGET+"?utm_source=x"}
SECRET = "NEVER-LOG-THIS"


def response(status=200, bytes_=CARD, body=None):
    r = Mock(status_code=status, content=bytes_, headers={"Content-Type": "image/jpeg"})
    r.json.return_value = body if body is not None else {
        "data":{"createPost":{"__typename":"PostActionSuccess","post":{"id":SECRET,"status":"sent"}}}
    }
    return r


class RawReleaseTests(unittest.TestCase):
    def setUp(self):
        self.http = Mock()
        self.http.post.return_value = response()
        self.contents = Mock(repository="zdenekbubak-glitch/Vesmir")
        self.before = Mock()
        self.read_live=Mock()
        self.logs = io.StringIO()
        self.receipt_mock=Mock()
        self.sleep_mock=Mock()
        self.addCleanup(patch.stopall)
        patch("publish_release.receipt", self.receipt_mock).start()
        patch("publish_release.time.sleep", self.sleep_mock).start()
        patch.dict("os.environ",{"BUFFER_API_KEY":SECRET}).start()
        self.send=publisher(self.http,self.contents,DAY,{"x":{"title":"Mock"}},self.read_live,
                            cards={"x":CARD},before_send=self.before)
        self.stack=contextlib.ExitStack()
        self.stack.enter_context(contextlib.redirect_stdout(self.logs))
        self.addCleanup(self.stack.close)

    def verify_no_create(self):
        self.contents.create.assert_not_called()

    def verify_gets(self, number):
        self.assertEqual(self.http.get.call_count,number)
        for args in self.http.get.call_args_list:
            self.assertEqual(args.args,(PAGES,))
            self.assertEqual(args.kwargs,dict(timeout=10,allow_redirects=False))

    def verify_no_send(self):
        self.verify_no_create()
        self.before.assert_not_called()
        self.http.post.assert_not_called()
        self.receipt_mock.assert_not_called()

    def test_404_then_exact(self):
        self.http.get.side_effect=[response(404),response()]
        self.assertEqual(self.send("x",PAYLOAD),"sent")
        self.verify_no_create()
        self.verify_gets(2)
        self.sleep_mock.assert_called_once_with(1)
        self.before.assert_called_once_with(PAYLOAD)
        self.http.post.assert_called_once()
        data=self.http.post.call_args.kwargs["json"]["variables"]["input"]
        self.assertEqual(data["assets"],[{"image":{"url":PAGES}}])
        self.assertEqual(data["metadata"]["twitter"]["thread"][1]["text"],PAYLOAD["tracked_url"])
        self.receipt_mock.assert_called_once()
        self.assertIn("Pages card HTTP 404",self.logs.getvalue())
        self.assertIn("starting single Buffer mutation",self.logs.getvalue())
        self.assertNotIn(SECRET,self.logs.getvalue())

    def test_transient_then_exact(self):
        self.http.get.side_effect=[requests.Timeout(SECRET),response(503),requests.ConnectionError(SECRET),response()]
        self.assertEqual(self.send("x",PAYLOAD),"sent")
        self.verify_gets(4)
        self.assertEqual([x.args[0] for x in self.sleep_mock.call_args_list],[1,2,4])
        self.http.post.assert_called_once()
        self.assertNotIn(SECRET,self.logs.getvalue())

    def test_transient_exhausted(self):
        self.http.get.return_value=response(404)
        with self.assertRaises(RuntimeError): self.send("x",PAYLOAD)
        self.verify_no_send()
        self.verify_gets(5)
        self.assertEqual([x.args[0] for x in self.sleep_mock.call_args_list],list(PAGES_RETRY_DELAYS))

    def test_wrong_bytes_fail_immediately(self):
        self.http.get.side_effect=[response(200,b"not the approved bytes"),response()]
        with self.assertRaises(RuntimeError): self.send("x",PAYLOAD)
        self.verify_no_send()
        self.verify_gets(1)
        self.sleep_mock.assert_not_called()

    def test_forbidden_or_redirect_not_retried(self):
        for status in (301,403):
            with self.subTest(status=status):
                self.http.reset_mock()
                self.contents.reset_mock()
                self.http.get.return_value=response(status)
                with self.assertRaises(RuntimeError): self.send("x",PAYLOAD)
                self.verify_no_send()
                self.verify_gets(1)
        self.sleep_mock.assert_not_called()

    def test_tls_failure_not_retried(self):
        self.http.get.side_effect=requests.exceptions.SSLError(SECRET)
        with self.assertRaises(RuntimeError): self.send("x",PAYLOAD)
        self.verify_no_send()
        self.verify_gets(1)
        self.sleep_mock.assert_not_called()
        self.assertNotIn(SECRET,self.logs.getvalue())

    def test_buffer_ambiguous_never_retried(self):
        self.http.get.return_value=response()
        self.http.post.side_effect=requests.Timeout(SECRET)
        with self.assertRaises(TimeoutError): self.send("x",PAYLOAD)
        self.verify_no_create()
        self.verify_gets(1)
        self.http.post.assert_called_once()
        self.receipt_mock.assert_not_called()
        self.assertNotIn(SECRET,self.logs.getvalue())
        self.assertIn("Buffer transport unconfirmed; no retry",self.logs.getvalue())

    def test_buffer_http_failure_never_retried(self):
        self.http.get.return_value=response()
        self.http.post.return_value=response(503)
        with self.assertRaises(RuntimeError): self.send("x",PAYLOAD)
        self.http.post.assert_called_once()
        self.receipt_mock.assert_not_called()
        self.assertIn("Buffer HTTP 503",self.logs.getvalue())

    def test_buffer_graphql_failure_never_retried(self):
        self.http.get.return_value=response()
        self.http.post.return_value=response(body={"errors":[{"message":SECRET}]})
        with self.assertRaises(RuntimeError): self.send("x",PAYLOAD)
        self.http.post.assert_called_once()
        self.receipt_mock.assert_not_called()
        self.assertNotIn(SECRET,self.logs.getvalue())
        self.assertIn("Buffer returned errors or no post ID",self.logs.getvalue())

    def verify_buffer_result_failure(self, body, expected):
        self.http.get.return_value = response()
        self.http.post.return_value = response(body=body)
        with self.assertRaises(RuntimeError):
            self.send("x", PAYLOAD)
        self.verify_no_create()
        self.verify_gets(1)
        self.before.assert_called_once_with(PAYLOAD)
        self.http.post.assert_called_once()
        self.receipt_mock.assert_not_called()
        self.assertIn(expected, self.logs.getvalue())
        self.assertNotIn(SECRET, self.logs.getvalue())
        self.assertIn("no retry", self.logs.getvalue())

    def test_query_requests_success_and_mutation_error(self):
        self.http.get.return_value = response()
        self.assertEqual(self.send("x", PAYLOAD), "sent")
        self.http.post.assert_called_once()
        query = self.http.post.call_args.kwargs["json"]["query"]
        self.assertIn("__typename", query)
        self.assertIn("... on PostActionSuccess { post { id status } }", query)
        self.assertIn("... on MutationError { message }", query)
        self.receipt_mock.assert_called_once()
        self.assertNotIn(SECRET, self.logs.getvalue())

    def test_buffer_typed_error_reports_safe_actionable_category(self):
        private_url = "https://private.example/path?token=" + SECRET
        private_email = "private@example.test"
        self.verify_buffer_result_failure({"data": {"createPost": {
            "__typename": "InvalidInputError",
            "message": f"Failed to download image URL {private_url} for {private_email} Alice Example",
        }}}, "typed error [InvalidInputError]: media URL or download")
        for value in (private_url, private_email, "Alice Example"):
            self.assertNotIn(value, self.logs.getvalue())

    def test_buffer_top_level_error_even_with_success_data(self):
        self.verify_buffer_result_failure({
            "data": {"createPost": {"__typename": "PostActionSuccess",
                                    "post": {"id": SECRET, "status": "sent"}}},
            "errors": [{"message": "Unauthorized " + SECRET,
                        "extensions": {"code": "UNAUTHORIZED"}}],
        }, "Buffer GraphQL error [UNAUTHORIZED]: authorization or permission")

    def test_buffer_unknown_type_and_message_do_not_leak(self):
        self.verify_buffer_result_failure({"data": {"createPost": {
            "__typename": SECRET,
            "message": "Unknown secret " + SECRET + " Alice Example",
        }}}, "typed error [OtherMutationError]: unclassified message withheld")
        self.assertNotIn("Alice Example", self.logs.getvalue())

    def test_buffer_unknown_type_with_id_not_confirmed(self):
        self.verify_buffer_result_failure({"data": {"createPost": {
            "__typename": SECRET, "post": {"id": SECRET, "status": "sent"},
        }}}, "unknown or missing createPost response type")

    def test_buffer_success_without_id_not_confirmed(self):
        self.verify_buffer_result_failure({"data": {"createPost": {
            "__typename": "PostActionSuccess", "post": {"status": "sent"},
        }}}, "success response lacks valid post ID")

    def test_buffer_non_object_body_not_confirmed(self):
        self.verify_buffer_result_failure(["not response", SECRET], "response malformed")

    def test_buffer_malformed_top_level_errors_not_confirmed(self):
        self.verify_buffer_result_failure({"errors": SECRET}, "GraphQL errors malformed")

    def test_buffer_unknown_code_not_leaked(self):
        self.verify_buffer_result_failure({"errors": [{"message": SECRET,
                "extensions": {"code": SECRET}}]}, "Buffer GraphQL error [OTHER]:")

    def test_buffer_unknown_status_not_leaked(self):
        self.verify_buffer_result_failure({"data": {"createPost": {
            "__typename": "PostActionSuccess", "post": {"id": SECRET, "status": SECRET},
        }}}, "success response has unknown post status")

    def test_buffer_malformed_json_not_confirmed(self):
        self.http.get.return_value = response()
        self.http.post.return_value = response()
        self.http.post.return_value.json.side_effect = ValueError(SECRET)
        with self.assertRaises(RuntimeError):
            self.send("x", PAYLOAD)
        self.http.post.assert_called_once()
        self.receipt_mock.assert_not_called()
        self.assertIn("response unreadable", self.logs.getvalue())
        self.assertNotIn(SECRET, self.logs.getvalue())

    def test_final_live_failure_no_mutation(self):
        self.http.get.return_value=response()
        self.before.side_effect=ValueError(SECRET)
        with self.assertRaises(ValueError): self.send("x",PAYLOAD)
        self.http.post.assert_not_called()
        self.receipt_mock.assert_not_called()
        self.assertNotIn(SECRET,self.logs.getvalue())

    def test_wrong_content_type_no_mutation(self):
        self.http.get.return_value = response()
        self.http.get.return_value.headers["Content-Type"] = "text/html"
        with self.assertRaisesRegex(RuntimeError, "unexpected content type"):
            self.send("x", PAYLOAD)
        self.verify_no_send()
        self.verify_gets(1)

    def test_receipt_failure_never_retries(self):
        self.http.get.return_value=response()
        self.receipt_mock.side_effect=RuntimeError(SECRET)
        with self.assertRaises(RuntimeError): self.send("x",PAYLOAD)
        self.http.post.assert_called_once()
        self.receipt_mock.assert_called_once()
        self.assertNotIn(SECRET,self.logs.getvalue())


if __name__=="__main__": unittest.main(verbosity=2)
