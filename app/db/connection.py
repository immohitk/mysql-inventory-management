
import mysql.connector

from app.config import DATABASE_CONFIG


class DatabaseConnection:
    """Manage the MySQL database connection lifecycle."""

    def __init__(self):
        self.connection = None

    def connect(self):
        """Open a MySQL connection."""
        if self.connection is None or not self.connection.is_connected():
            self.connection = mysql.connector.connect(**DATABASE_CONFIG)

        return self.connection

    def start_transaction(self):
        """Start a new explicit transaction.

        Refuse to reuse an already-active transaction so that this
        operation cannot silently join unrelated transactional work.
        """
        connection = self.connect()

        if connection.in_transaction:
            raise RuntimeError(
                "Cannot start a purchase transaction: "
                "the database connection already has an active transaction."
            )

        connection.start_transaction()

    def execute(self, query, params=None):
        """Execute a SQL query and return the cursor."""
        connection = self.connect()
        cursor = connection.cursor()

        cursor.execute(query, params or ())

        return cursor

    def commit(self):
        """Commit the current transaction."""
        if self.connection is not None:
            self.connection.commit()

    def rollback(self):
        """Rollback the current transaction."""
        if self.connection is not None:
            self.connection.rollback()

    def close(self):
        """Close the database connection."""
        if self.connection is not None and self.connection.is_connected():
            self.connection.close()

        self.connection = None
