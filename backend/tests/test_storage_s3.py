import os
from unittest.mock import MagicMock, patch

import pytest

from app.core.storage import S3Storage, get_storage


def test_s3_requires_bucket():
    with patch.dict(os.environ, {"STORAGE_BACKEND": "s3"}, clear=False):
        os.environ.pop("S3_BUCKET", None)
        with pytest.raises(RuntimeError):
            S3Storage()


def test_s3_save_read_delete_exists():
    mock_client = MagicMock()
    mock_boto3 = MagicMock()
    mock_boto3.client.return_value = mock_client
    with patch.dict(os.environ, {"STORAGE_BACKEND": "s3", "S3_BUCKET": "bucket"}, clear=False):
        with patch("builtins.__import__", side_effect=lambda name, *a, **k: mock_boto3 if name == "boto3" else __import__(name, *a, **k)):
            storage = S3Storage()
    # patch client directly
    storage.client = mock_client
    storage.bucket = "bucket"
    key = storage.save("abc123", b"hello")
    assert key == "abc123"
    mock_client.put_object.assert_called_once_with(
        Bucket="bucket", Key="abc123", Body=b"hello", ACL="private"
    )
    mock_client.get_object.return_value = {"Body": MagicMock(read=lambda: b"hello")}
    assert storage.read("abc123") == b"hello"
    assert storage.exists("abc123") is True
    storage.delete("abc123")
    mock_client.delete_object.assert_called_once()


def test_local_default():
    with patch.dict(os.environ, {"STORAGE_BACKEND": "local"}, clear=False):
        s = get_storage()
        from app.core.storage import LocalStorage
        assert isinstance(s, LocalStorage)


def _mock_s3(mock_client):
    mock_boto3 = MagicMock()
    mock_boto3.client.return_value = mock_client
    with patch.dict(os.environ, {"STORAGE_BACKEND": "s3", "S3_BUCKET": "bucket"}, clear=False):
        with patch(
            "builtins.__import__",
            side_effect=lambda name, *a, **k: (
                mock_boto3 if name == "boto3" else __import__(name, *a, **k)
            ),
        ):
            storage = S3Storage()
    return storage


@pytest.mark.parametrize("key", ["../secret", "a/b", r"a\b", ""])
def test_s3_rejects_unsafe_object_keys(key):
    storage = _mock_s3(MagicMock())
    with pytest.raises(ValueError):
        storage.save(key, b"content")


def test_s3_exists_returns_false_only_for_missing_objects():
    class FakeAwsError(Exception):
        def __init__(self, code, status):
            self.response = {
                "Error": {"Code": code},
                "ResponseMetadata": {"HTTPStatusCode": status},
            }

    client = MagicMock()
    storage = _mock_s3(client)
    client.head_object.side_effect = FakeAwsError("404", 404)
    assert storage.exists("safe-key") is False

    denied = FakeAwsError("AccessDenied", 403)
    client.head_object.side_effect = denied
    with pytest.raises(FakeAwsError) as error:
        storage.exists("safe-key")
    assert error.value is denied


def test_s3_delete_surfaces_iam_errors():
    client = MagicMock()
    storage = _mock_s3(client)
    denied = RuntimeError("access denied")
    client.delete_object.side_effect = denied

    with pytest.raises(RuntimeError, match="access denied"):
        storage.delete("safe-key")


def test_unknown_storage_backend_is_rejected():
    with patch.dict(os.environ, {"STORAGE_BACKEND": "s33"}, clear=False):
        with pytest.raises(ValueError, match="Unsupported storage backend"):
            get_storage()
