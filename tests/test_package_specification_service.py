"""Tests for reusable package specification setup."""

import pytest

from app.services.package_specification_service import PackageSpecificationService


class Cursor:
    def __init__(self, row=None, lastrowid=31, rowcount=1):
        self.row = row
        self.lastrowid = lastrowid
        self.rowcount = rowcount
        self.closed = False

    def fetchone(self):
        return self.row

    def fetchall(self):
        return []

    def close(self):
        self.closed = True


class FakeDB:
    def __init__(self, form=None):
        self.form = form
        self.calls = []
        self.commits = 0
        self.rollbacks = 0

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        if "SELECT id FROM package_forms" in sql:
            return Cursor(row=self.form)
        return Cursor(lastrowid=31)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def test_create_reuses_existing_package_form_and_creates_specification():
    db = FakeDB(form=(8,))
    result = PackageSpecificationService(db).create("Bottle", "500 ml")
    assert result == 31
    assert len(db.calls) == 2
    assert db.calls[1][1] == (8, "500 ml")
    assert db.commits == 1


def test_create_adds_missing_package_form_then_specification():
    db = FakeDB(form=None)
    PackageSpecificationService(db).create("Carton", "12 pack")
    assert len(db.calls) == 3
    assert "INSERT INTO package_forms" in db.calls[1][0]
    assert db.calls[2][1] == (31, "12 pack")


def test_create_validates_field_lengths_before_database_access():
    db = FakeDB()
    with pytest.raises(ValueError, match="100 characters"):
        PackageSpecificationService(db).create("x" * 101, "Spec")
    assert db.calls == []


def test_create_requires_names():
    with pytest.raises(ValueError, match="Package form is required"):
        PackageSpecificationService(FakeDB()).create(" ", "Spec")
