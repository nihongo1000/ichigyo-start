import base64
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import sign_release


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bundle = Path(self.tmp.name)
        self.secret = Ed25519PrivateKey.generate()
        self.review = {
            "profile": sign_release.PROFILE,
            "type": "DEFAULT",
            "reviewed_at": int(time.time()),
            "checks": dict.fromkeys(sign_release.REVIEW_CHECKS, True),
            "self_score": 95,
            "files": {},
        }
        filenames = [*sign_release.BUNDLE_FILES, '採点-' + 'a' * 64 + '.response.txt',
                     '強調-' + 'a' * 64 + '.response.txt']
        for name in filenames:
            (self.bundle / name).write_bytes(b"review fixture")
            self.review["files"][name] = sign_release.digest(b"review fixture")
        self.sign()

    def sign(self):
        raw = json.dumps(self.review).encode()
        (self.bundle / "review.json").write_bytes(raw)
        (self.bundle / "review.sig").write_bytes(base64.b64encode(self.secret.sign(raw)))

    def check(self):
        return sign_release.check_review(self.bundle, self.secret.public_key())

    def test_accepts_signature_and_exact_files(self):
        self.assertEqual(self.check()[0], self.review)

    def test_rejects_a_change_after_signing(self):
        (self.bundle / "plain.html").write_bytes(b"changed")
        with self.assertRaisesRegex(SystemExit, "Reviewed file changed"):
            self.check()

    def test_rejects_unsigned_review(self):
        (self.bundle / "review.json").write_bytes(b"{}")
        with self.assertRaises(InvalidSignature):
            self.check()

    def test_rejects_even_signed_approval_with_a_missing_check(self):
        self.review["checks"]["all_images_visually_checked"] = False
        self.sign()
        with self.assertRaisesRegex(SystemExit, "every required check"):
            self.check()

    def test_rejects_even_signed_approval_with_low_self_score(self):
        self.review["self_score"] = 89
        self.sign()
        with self.assertRaisesRegex(SystemExit, "90 points"):
            self.check()

    def test_rejects_unknown_article_type(self):
        self.review["type"] = "LIST"
        self.sign()
        with self.assertRaisesRegex(SystemExit, "validator profile"):
            self.check()

    def test_rejects_missing_diagram_before_reading_media(self):
        with patch.object(sign_release, "wordpress_read") as api:
            with self.assertRaisesRegex(SystemExit, "explanatory diagram"):
                sign_release.check_media(
                    "https://example.invalid", {"media": {"1": "abc", "2": "def"}},
                    {"featured_media": 1}, {"2": "h2-photo"},
                )
            api.assert_not_called()


if __name__ == "__main__":
    unittest.main()
