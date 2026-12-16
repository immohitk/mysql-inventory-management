
import unittest
from unittest.mock import MagicMock, patch

from app.db.connection import DatabaseConnection


class TestDatabaseConnection(unittest.TestCase):
    def setUp(self):
        self.db = DatabaseConnection()

    @patch("app.db.connection.mysql.connector.connect")
    def test_start_transaction_opens_connection_and_starts_transaction(
        self,
        mock_connect,
    ):
        connection = MagicMock()
        connection.in_transaction = False
        mock_connect.return_value = connection

        self.db.start_transaction()

        mock_connect.assert_called_once()
        connection.start_transaction.assert_called_once_with()

    @patch("app.db.connection.mysql.connector.connect")
    def test_start_transaction_reuses_existing_connection(
        self,
        mock_connect,
    ):
        connection = MagicMock()
        connection.is_connected.return_value = True
        connection.in_transaction = False
        self.db.connection = connection

        self.db.start_transaction()

        mock_connect.assert_not_called()
        connection.start_transaction.assert_called_once_with()

    @patch("app.db.connection.mysql.connector.connect")
    def test_start_transaction_rejects_existing_active_transaction(
        self,
        mock_connect,
    ):
        connection = MagicMock()
        connection.in_transaction = True
        mock_connect.return_value = connection

        with self.assertRaisesRegex(
            RuntimeError,
            "already has an active transaction",
        ):
            self.db.start_transaction()

        connection.start_transaction.assert_not_called()

    @patch("app.db.connection.mysql.connector.connect")
    def test_start_transaction_propagates_connection_failure(
        self,
        mock_connect,
    ):
        mock_connect.side_effect = RuntimeError("connection failed")

        with self.assertRaisesRegex(RuntimeError, "connection failed"):
            self.db.start_transaction()

        self.assertIsNone(self.db.connection)

    @patch("app.db.connection.mysql.connector.connect")
    def test_start_transaction_propagates_start_failure(
        self,
        mock_connect,
    ):
        connection = MagicMock()
        connection.in_transaction = False
        connection.start_transaction.side_effect = RuntimeError(
            "transaction start failed"
        )
        mock_connect.return_value = connection

        with self.assertRaisesRegex(
            RuntimeError,
            "transaction start failed",
        ):
            self.db.start_transaction()

        connection.start_transaction.assert_called_once_with()

    def test_rollback_calls_underlying_connection(self):
        connection = MagicMock()
        self.db.connection = connection

        self.db.rollback()

        connection.rollback.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
