"""Upgrading an install from before FTP/weight history must keep the values."""

import datetime

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


@pytest.mark.django_db(transaction=True)
def test_ftp_and_weight_are_carried_into_history():
    executor = MigrationExecutor(connection)
    executor.migrate([("accounts", "0001_initial")])
    old_apps = executor.loader.project_state([("accounts", "0001_initial")]).apps
    User = old_apps.get_model("accounts", "User")
    rider = User.objects.create(
        username="old-rider",
        ftp=307,
        weight_kg="86.0",
        date_joined=datetime.datetime(2026, 3, 15, tzinfo=datetime.UTC),
    )
    User.objects.create(username="no-numbers")

    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())

    from apps.accounts.models import User as CurrentUser

    upgraded = CurrentUser.objects.get(pk=rider.pk)
    assert upgraded.ftp == 307
    assert float(upgraded.weight_kg) == 86.0
    assert upgraded.ftp_history.get().effective_date == datetime.date(2026, 3, 15)
    assert CurrentUser.objects.get(username="no-numbers").ftp is None
