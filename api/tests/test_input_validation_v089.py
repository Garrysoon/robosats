import json
import os
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from api.utils import parse_int_param, verify_signed_message

User = get_user_model()


class InputValidationAndUpstreamFixesTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="validation_robot")
        self.client.force_authenticate(user=self.user)

    def test_parse_int_param_valid(self):
        val, err = parse_int_param("42", 1057, {"param": "currency"})
        self.assertEqual(val, 42)
        self.assertIsNone(err)

    def test_parse_int_param_invalid(self):
        for bad in ("abc", "1 OR 1=1", None, ""):
            val, err = parse_int_param(bad, 1057, {"param": "currency"})
            self.assertIsNone(val)
            self.assertEqual(err["error_code"], 1057)
            self.assertIn("currency", err["bad_request"])

    def test_book_malformed_query_returns_400(self):
        resp = self.client.get("/api/book/?currency=1%20OR%201=1")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["error_code"], 1057)

        resp2 = self.client.get("/api/book/?type=invalid")
        self.assertEqual(resp2.status_code, 400)
        self.assertEqual(resp2.json()["error_code"], 1057)

    def test_order_get_malformed_id_returns_400(self):
        resp = self.client.get("/api/order/?order_id=not_an_int")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["error_code"], 1042)

    def test_chat_get_malformed_params_returns_400(self):
        resp = self.client.get("/api/chat/?order_id=abc")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["error_code"], 6004)

        resp2 = self.client.get("/api/chat/?order_id=1&offset=xyz")
        self.assertEqual(resp2.status_code, 400)
        self.assertEqual(resp2.json()["error_code"], 6004)

    @patch("api.utils.gnupg.GPG")
    def test_verify_signed_message_undoes_dash_escaping(self, mock_gpg_cls):
        mock_gpg = MagicMock()
        mock_gpg_cls.return_value = mock_gpg
        mock_gpg.import_keys.return_value = MagicMock(fingerprints=["FP123"])
        mock_gpg.verify.return_value = MagicMock(valid=True, fingerprint="FP123")

        signed = (
            "-----BEGIN PGP SIGNED MESSAGE-----\n"
            "Hash: SHA512\n\n"
            "line1\r\n"
            "- - item with dash\r\n"
            "- -----BEGIN PGP MESSAGE-----\r\n"
            "-----BEGIN PGP SIGNATURE-----\n"
            "sigdata\n"
            "-----END PGP SIGNATURE-----"
        )
        valid, content = verify_signed_message("PUBKEY", signed)
        self.assertTrue(valid)
        self.assertEqual(
            content,
            "line1\n- item with dash\n-----BEGIN PGP MESSAGE-----",
        )

    def test_gumpellite_removed_from_federation(self):
        fed_path = os.path.join(settings.BASE_DIR, "api", "federation.json")
        with open(fed_path, "r", encoding="utf-8") as f:
            fed = json.load(f)
        self.assertNotIn("gumpellite", fed)
