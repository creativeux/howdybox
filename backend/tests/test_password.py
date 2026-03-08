from app.password import hash_password, verify_password


class TestHashPassword:
    def test_returns_bcrypt_hash(self):
        h = hash_password("secret123")
        assert h.startswith("$2b$")

    def test_different_passwords_different_hashes(self):
        h1 = hash_password("password1")
        h2 = hash_password("password2")
        assert h1 != h2

    def test_same_password_different_salts(self):
        h1 = hash_password("same")
        h2 = hash_password("same")
        assert h1 != h2


class TestVerifyPassword:
    def test_correct_password(self):
        h = hash_password("correct")
        assert verify_password("correct", h) is True

    def test_wrong_password(self):
        h = hash_password("correct")
        assert verify_password("wrong", h) is False


class TestEdgeCases:
    def test_empty_string(self):
        h = hash_password("")
        assert verify_password("", h) is True

    def test_unicode_password(self):
        pw = "\U0001f512\u00e9\u00f1\u00fc\u2603password"
        h = hash_password(pw)
        assert verify_password(pw, h) is True

    def test_72_byte_limit(self):
        """bcrypt truncates at 72 bytes — passwords beyond are equivalent."""
        base = "a" * 72
        h = hash_password(base)
        assert verify_password(base + "extra", h) is True
