import base64
import importlib
import json
from pathlib import Path
import stat
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch


class ReminderStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.store = importlib.import_module("reminder_store")
        self.data_dir = Path(self.temporary_directory.name) / "data"
        self.reminder_file = self.data_dir / "reminders.json"
        self.settings_file = self.data_dir / "reminder_settings.json"
        self.original_paths = (
            self.store.DATA_DIR,
            self.store.REMINDER_FILE,
            self.store.SETTINGS_FILE,
        )
        self.addCleanup(self.restore_paths)
        self.store.DATA_DIR = self.data_dir
        self.store.REMINDER_FILE = self.reminder_file
        self.store.SETTINGS_FILE = self.settings_file

    def restore_paths(self):
        (self.store.DATA_DIR,
         self.store.REMINDER_FILE,
         self.store.SETTINGS_FILE) = self.original_paths

    def put_json(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def record(self, reminder_id, completed=False, completed_at=None):
        result = {
            "id": reminder_id,
            "title": reminder_id,
            "details": "",
            "remind_at": "2030-01-01T00:00:00+00:00",
            "completed": completed,
            "created_at": "2029-12-01T00:00:00+00:00",
        }
        if completed_at is not None:
            result["completed_at"] = completed_at
        return result

    def snapshots(self):
        return tuple(
            (path.exists(), path.read_bytes() if path.exists() else None)
            for path in (self.reminder_file, self.settings_file)
        )

    def test_allowed_retention_values_are_saved(self):
        for days in self.store.ALLOWED_RETENTION_DAYS:
            with self.subTest(days=days):
                self.assertEqual(self.store.set_retention_days(days), days)
                self.assertEqual(self.store.get_retention_days(), days)

    def test_rejected_values_do_not_create_or_modify_storage(self):
        for days in (0, -1, 1, 6, 8, 365, 7.0, "7", None, True, False):
            with self.subTest(days=days):
                before = self.snapshots()
                with self.assertRaises(self.store.InvalidRetentionValue):
                    self.store.set_retention_days(days)
                self.assertEqual(self.snapshots(), before)
                self.assertFalse(self.data_dir.exists())

    def test_retention_cleanup_removes_only_old_completed_reminders(self):
        now = self.store.datetime(2030, 3, 1, tzinfo=self.store.current_time().tzinfo)
        recent = (now - self.store.timedelta(days=6)).isoformat()
        expired = (now - self.store.timedelta(days=8)).isoformat()
        reminders = [
            self.record("active"),
            self.record("recent", True, recent),
            self.record("expired", True, expired),
            self.record("legacy", True),
            self.record("invalid-time", True, "not-a-date"),
        ]
        self.put_json(self.reminder_file, reminders)
        self.put_json(self.settings_file, {"retention_days": 30})
        with patch.object(self.store, "current_time", return_value=now):
            self.store.set_retention_days(7)
        saved = json.loads(self.reminder_file.read_text(encoding="utf-8"))
        self.assertEqual(
            {item["id"] for item in saved},
            {"active", "recent", "legacy", "invalid-time"},
        )
        self.assertEqual(
            json.loads(self.settings_file.read_text(encoding="utf-8")),
            {"retention_days": 7},
        )
        self.assertIn("completed_at", next(x for x in saved if x["id"] == "legacy"))

    def test_missing_files_use_defaults_and_retention_creates_settings(self):
        self.assertEqual(self.store.get_retention_days(), 30)
        self.assertFalse(self.settings_file.exists())
        self.assertEqual(self.store.load_reminders(), [])
        self.assertEqual(self.reminder_file.read_bytes(), b"[]")
        self.store.set_retention_days(14)
        self.assertEqual(json.loads(self.settings_file.read_text()), {"retention_days": 14})

    def test_settings_absence_rollback_after_settings_write_wrapper_failure(self):
        self.put_json(self.reminder_file, [self.record("keep")])
        reminder_bytes = self.reminder_file.read_bytes()
        real_replace = self.store._replace_bytes
        with patch.object(self.store, "_replace_bytes") as replace:
            def fail_settings(path, data):
                if path == self.settings_file:
                    raise OSError("injected settings replacement failure")
                return real_replace(path, data)

            replace.side_effect = fail_settings
            with self.assertRaisesRegex(OSError, "injected settings"):
                self.store.set_retention_days(14)
        self.assertEqual(self.reminder_file.read_bytes(), reminder_bytes)
        self.assertFalse(self.settings_file.exists())
        self.assertFalse(self.store._journal_file().exists())

    def test_malformed_reminder_json_preserves_both_files(self):
        self.data_dir.mkdir(parents=True)
        self.reminder_file.write_bytes(b"{broken")
        self.settings_file.write_bytes(b'{"retention_days":30}')
        before = self.snapshots()
        with self.assertRaises(self.store.InvalidStoredData):
            self.store.set_retention_days(14)
        self.assertEqual(self.snapshots(), before)

    def test_structurally_invalid_reminders_preserve_both_files(self):
        self.put_json(self.reminder_file, {"not": "a list"})
        self.settings_file.write_bytes(b'{"retention_days":30}')
        before = self.snapshots()
        with self.assertRaises(self.store.InvalidStoredData):
            self.store.set_retention_days(14)
        self.assertEqual(self.snapshots(), before)

    def test_incomplete_old_completed_record_blocks_cleanup_and_mutations_without_writes(self):
        old = (self.store.current_time() - self.store.timedelta(days=400)).isoformat()
        malformed = {
            "id": "incomplete", "title": "Old", "details": "",
            "remind_at": "2030-01-01T00:00:00+00:00", "completed": True,
            "completed_at": old,
        }
        self.put_json(self.reminder_file, [malformed])
        self.put_json(self.settings_file, {"retention_days": 7})
        before = self.snapshots()
        operations = (
            lambda: self.store.set_retention_days(14),
            self.store.cleanup_expired_reminders,
            self.store.get_reminders,
            lambda: self.store.create_reminder("new", "", "2030-02-01T00:00:00+00:00"),
            lambda: self.store.complete_reminder("incomplete"),
            lambda: self.store.delete_reminder("incomplete"),
        )
        for operation in operations:
            with self.subTest(operation=operation):
                with self.assertRaises(self.store.InvalidStoredData):
                    operation()
                self.assertEqual(self.snapshots(), before)
                self.assertFalse(self.store._journal_file().exists())

    def test_wrong_typed_required_or_optional_fields_are_rejected(self):
        invalid_rows = (
            {**self.record("x"), "completed": 1},
            {**self.record("x"), "created_at": None},
            {**self.record("x"), "completed_at": 123},
        )
        for row in invalid_rows:
            with self.subTest(row=row):
                self.put_json(self.reminder_file, [row])
                self.put_json(self.settings_file, {"retention_days": 30})
                before = self.snapshots()
                with self.assertRaises(self.store.InvalidStoredData):
                    self.store.load_reminders()
                self.assertEqual(self.snapshots(), before)

    def test_structurally_invalid_settings_preserve_both_files(self):
        self.put_json(self.reminder_file, [self.record("keep")])
        self.settings_file.write_text("[]", encoding="utf-8")
        before = self.snapshots()
        with self.assertRaises(self.store.InvalidStoredData):
            self.store.set_retention_days(14)
        self.assertEqual(self.snapshots(), before)

    def test_invalid_settings_json_is_not_treated_as_default(self):
        self.settings_file.parent.mkdir(parents=True)
        self.settings_file.write_bytes(b"{")
        before = self.snapshots()
        with self.assertRaises(self.store.InvalidStoredData):
            self.store.get_retention_days()
        self.assertEqual(self.snapshots(), before)

    def test_journal_creation_failure_leaves_both_files_unchanged(self):
        self.put_json(self.reminder_file, [self.record("keep")])
        self.put_json(self.settings_file, {"retention_days": 30})
        before = self.snapshots()
        real_replace = self.store.os.replace
        prepared_install_failed = threading.Event()

        def fail_prepared_journal_replace(source, target):
            if Path(target) == self.store._journal_file():
                payload = json.loads(Path(source).read_bytes())
                if payload.get("state") == "prepared" and not prepared_install_failed.is_set():
                    prepared_install_failed.set()
                    raise OSError("injected prepared journal os.replace failure")
            return real_replace(source, target)

        with patch.object(self.store.os, "replace", side_effect=fail_prepared_journal_replace):
            with self.assertRaisesRegex(OSError, "prepared journal os.replace"):
                self.store.set_retention_days(14)

        self.assertTrue(prepared_install_failed.is_set(), "prepared journal os.replace was not reached")
        self.assertEqual(self.snapshots(), before)
        self.assertFalse(self.store._journal_file().exists())

    def test_committed_marker_failure_rolls_back_both_files(self):
        self.put_json(self.reminder_file, [self.record("keep")])
        self.put_json(self.settings_file, {"retention_days": 30})
        before = self.snapshots()
        real_replace = self.store.os.replace
        committed_install_failed = threading.Event()
        prepared_journal_observed = threading.Event()
        partial_transaction_observed = threading.Event()
        rollback_replace_observed = threading.Event()

        def fail_committed_journal_replace_once(source, target):
            if Path(target) == self.store._journal_file():
                payload = json.loads(Path(source).read_bytes())
                if payload.get("state") == "committed" and not committed_install_failed.is_set():
                    prepared = json.loads(self.store._journal_file().read_bytes())
                    prepared_journal_observed.set()
                    if (
                        prepared.get("state") == "prepared"
                        and self.reminder_file.read_bytes() != before[0][1]
                        and json.loads(self.settings_file.read_text())["retention_days"] == 14
                    ):
                        partial_transaction_observed.set()
                    committed_install_failed.set()
                    raise OSError("injected committed journal os.replace failure")
            if Path(target) == self.reminder_file and Path(source).read_bytes() == before[0][1]:
                rollback_replace_observed.set()
            return real_replace(source, target)

        with patch.object(self.store.os, "replace", side_effect=fail_committed_journal_replace_once):
            with self.assertRaisesRegex(OSError, "committed journal os.replace"):
                self.store.set_retention_days(14)

        self.assertTrue(committed_install_failed.is_set(), "committed journal os.replace was not reached")
        self.assertTrue(prepared_journal_observed.is_set(), "prepared journal was not present at commit failure")
        self.assertTrue(partial_transaction_observed.is_set(), "both data replacements did not precede commit failure")
        self.assertTrue(rollback_replace_observed.is_set(), "reminder snapshot was not restored")
        self.assertEqual(self.snapshots(), before)
        self.assertFalse(self.store._journal_file().exists())

    def test_temporary_file_cleanup_failure_does_not_mask_success(self):
        self.put_json(self.reminder_file, [self.record("keep")])
        self.put_json(self.settings_file, {"retention_days": 30})
        with patch.object(
            self.store,
            "_cleanup_temporary_file",
            side_effect=OSError("injected temporary cleanup failure"),
        ) as cleanup:
            self.assertEqual(self.store.set_retention_days(14), 14)
        self.assertTrue(cleanup.called)
        self.assertEqual(self.store.get_retention_days(), 14)

    def test_atomic_reminders_replace_failure_rolls_back(self):
        self.put_json(self.reminder_file, [self.record("keep")])
        self.put_json(self.settings_file, {"retention_days": 30})
        before = self.snapshots()
        real_replace = self.store.os.replace
        initial_replace_failed = threading.Event()
        recovery_replace_succeeded = threading.Event()

        def fail_initial_reminders_replace_once(source, target):
            if Path(target) == self.reminder_file:
                source_bytes = Path(source).read_bytes()
                if source_bytes != before[0][1] and not initial_replace_failed.is_set():
                    initial_replace_failed.set()
                    raise OSError("injected initial reminders os.replace failure")
                if source_bytes == before[0][1]:
                    recovery_replace_succeeded.set()
            return real_replace(source, target)

        with patch.object(self.store.os, "replace", side_effect=fail_initial_reminders_replace_once):
            with self.assertRaisesRegex(OSError, "initial reminders os.replace"):
                self.store.set_retention_days(14)

        self.assertTrue(initial_replace_failed.is_set(), "initial reminders os.replace was not reached")
        self.assertTrue(recovery_replace_succeeded.is_set(), "rollback did not replace the original reminders bytes")
        self.assertEqual(self.snapshots(), before)
        self.assertFalse(self.store._journal_file().exists())

    def test_atomic_settings_replace_failure_after_reminders_replace_rolls_back(self):
        self.put_json(self.reminder_file, [self.record("keep")])
        self.put_json(self.settings_file, {"retention_days": 30})
        before = self.snapshots()
        real_replace = self.store.os.replace
        reminders_replaced = threading.Event()
        settings_failed = threading.Event()
        recovery_reminders_restored = threading.Event()
        recovery_settings_restored = threading.Event()

        def fail_actual_settings_replace_once(source, target):
            source_bytes = Path(source).read_bytes()
            if Path(target) == self.reminder_file:
                result = real_replace(source, target)
                if source_bytes == before[0][1]:
                    recovery_reminders_restored.set()
                else:
                    reminders_replaced.set()
                return result
            if Path(target) == self.settings_file:
                self.assertTrue(reminders_replaced.is_set())
                if not settings_failed.is_set():
                    self.assertNotEqual(self.reminder_file.read_bytes(), before[0][1])
                    self.assertEqual(self.settings_file.read_bytes(), before[1][1])
                    settings_failed.set()
                    raise OSError("injected os.replace settings failure")
                self.assertTrue(recovery_reminders_restored.is_set())
                result = real_replace(source, target)
                if source_bytes == before[1][1]:
                    recovery_settings_restored.set()
                return result
            return real_replace(source, target)

        with patch.object(self.store.os, "replace", side_effect=fail_actual_settings_replace_once):
            with self.assertRaisesRegex(OSError, "os.replace settings"):
                self.store.set_retention_days(14)
        self.assertTrue(settings_failed.is_set(), "actual settings os.replace was not reached")
        self.assertTrue(recovery_reminders_restored.is_set(), "recovery did not replace the original reminders bytes")
        self.assertTrue(recovery_settings_restored.is_set(), "recovery did not replace the original settings bytes")
        self.assertEqual(self.snapshots(), before)
        self.assertFalse(self.store._journal_file().exists())

    def test_file_fsync_failure_rolls_back_without_changing_stored_files(self):
        self.put_json(self.reminder_file, [self.record("keep")])
        self.put_json(self.settings_file, {"retention_days": 30})
        before = self.snapshots()
        real_fsync = self.store.os.fsync
        real_readlink = self.store.os.readlink
        initial_fsync_failed = threading.Event()
        recovery_file_fsync_succeeded = threading.Event()

        def fail_reminders_temp_fsync_once(descriptor):
            fd_path = Path(real_readlink(f"/proc/self/fd/{descriptor}"))
            is_reminders_temp = (
                fd_path.parent == self.data_dir
                and fd_path.name.startswith(".reminders.json.")
            )
            if is_reminders_temp and not initial_fsync_failed.is_set():
                initial_fsync_failed.set()
                raise OSError("injected reminders temporary-file fsync failure")
            if is_reminders_temp:
                recovery_file_fsync_succeeded.set()
            return real_fsync(descriptor)

        with patch.object(self.store.os, "fsync", side_effect=fail_reminders_temp_fsync_once):
            with self.assertRaisesRegex(OSError, "reminders temporary-file fsync"):
                self.store.set_retention_days(14)

        self.assertTrue(initial_fsync_failed.is_set(), "reminders temporary-file fsync was not reached")
        self.assertTrue(recovery_file_fsync_succeeded.is_set(), "recovery could not sync restored reminders")
        self.assertEqual(self.snapshots(), before)
        self.assertFalse(self.store._journal_file().exists())

    def test_directory_fsync_failure_after_reminders_replace_rolls_back(self):
        self.put_json(self.reminder_file, [self.record("keep")])
        self.put_json(self.settings_file, {"retention_days": 30})
        before = self.snapshots()
        real_fsync = self.store.os.fsync
        real_fstat = self.store.os.fstat
        real_replace = self.store.os.replace
        reminders_replaced = threading.Event()
        target_directory_fsync_failed = threading.Event()
        recovery_directory_fsync_succeeded = threading.Event()

        def observe_reminders_replace(source, target):
            source_bytes = Path(source).read_bytes()
            result = real_replace(source, target)
            if Path(target) == self.reminder_file and source_bytes != before[0][1]:
                reminders_replaced.set()
            return result

        def fail_target_directory_fsync_once(descriptor):
            is_directory = stat.S_ISDIR(real_fstat(descriptor).st_mode)
            if reminders_replaced.is_set() and is_directory and not target_directory_fsync_failed.is_set():
                self.assertNotEqual(self.reminder_file.read_bytes(), before[0][1])
                target_directory_fsync_failed.set()
                raise OSError("injected post-reminders directory fsync failure")
            if reminders_replaced.is_set() and is_directory:
                recovery_directory_fsync_succeeded.set()
            return real_fsync(descriptor)

        with patch.object(self.store.os, "replace", side_effect=observe_reminders_replace), patch.object(
            self.store.os, "fsync", side_effect=fail_target_directory_fsync_once
        ):
            with self.assertRaisesRegex(OSError, "post-reminders directory fsync"):
                self.store.set_retention_days(14)

        self.assertTrue(reminders_replaced.is_set(), "reminders replacement did not precede directory fsync")
        self.assertTrue(target_directory_fsync_failed.is_set(), "target directory fsync was not reached")
        self.assertTrue(recovery_directory_fsync_succeeded.is_set(), "recovery directory sync did not complete")
        self.assertEqual(self.snapshots(), before)
        self.assertFalse(self.store._journal_file().exists())

    def _make_prepared_interruption(self, settings_exists=True):
        self.put_json(self.reminder_file, [self.record("original")])
        if settings_exists:
            self.put_json(self.settings_file, {"retention_days": 30})
        snapshots = self.store._snapshot_files()
        self.store._write_journal("prepared", snapshots)
        self.store._replace_bytes(
            self.reminder_file,
            json.dumps([self.record("partially-written")]).encode("utf-8"),
        )
        return snapshots

    def test_interrupted_between_file_replacements_recovers_originals(self):
        snapshots = self._make_prepared_interruption()
        self.assertEqual(
            json.loads(self.reminder_file.read_text()),
            [self.record("partially-written")],
        )
        self.assertEqual(
            self.settings_file.read_bytes(),
            base64.b64decode(snapshots[self.settings_file.name]["data"]),
        )
        self.assertTrue(self.reminder_file.exists())
        self.assertTrue(self.settings_file.exists())
        self.assertTrue(self.store._journal_file().exists())
        result = self.store.load_reminders()
        self.assertEqual([item["id"] for item in result], ["original"])
        self.assertEqual(self.store.get_retention_days(), 30)
        self.assertEqual(
            self.reminder_file.read_bytes(),
            base64.b64decode(snapshots[self.reminder_file.name]["data"]),
        )
        self.assertEqual(
            self.settings_file.read_bytes(),
            base64.b64decode(snapshots[self.settings_file.name]["data"]),
        )
        self.assertFalse(self.store._journal_file().exists())

    def test_recovery_restores_originally_absent_settings_file(self):
        snapshots = self._make_prepared_interruption(settings_exists=False)
        self.assertEqual(
            json.loads(self.reminder_file.read_text()),
            [self.record("partially-written")],
        )
        self.assertFalse(self.settings_file.exists())
        self.assertTrue(self.store._journal_file().exists())
        self.put_json(self.settings_file, {"retention_days": 14})
        self.assertTrue(self.settings_file.exists())
        self.store.load_reminders()
        self.assertEqual(
            self.reminder_file.read_bytes(),
            base64.b64decode(snapshots[self.reminder_file.name]["data"]),
        )
        self.assertTrue(self.reminder_file.exists())
        self.assertFalse(self.settings_file.exists())
        self.assertFalse(self.store._journal_file().exists())

    def test_recovery_interruption_is_idempotent_and_retryable(self):
        original = self._make_prepared_interruption()
        self.put_json(self.settings_file, {"retention_days": 14})
        real_replace = self.store._replace_bytes
        failed = {"done": False}

        def fail_during_recovery(path, data):
            if path == self.settings_file and not failed["done"]:
                failed["done"] = True
                raise OSError("injected recovery interruption")
            return real_replace(path, data)

        with patch.object(self.store, "_replace_bytes", side_effect=fail_during_recovery):
            with self.assertRaisesRegex(OSError, "injected recovery"):
                self.store.load_reminders()
        self.assertTrue(self.store._journal_file().exists())
        self.assertEqual(
            self.reminder_file.read_bytes(),
            base64.b64decode(original[self.reminder_file.name]["data"]),
        )
        self.assertEqual(
            json.loads(self.settings_file.read_text()), {"retention_days": 14}
        )
        self.assertTrue(self.reminder_file.exists())
        self.assertTrue(self.settings_file.exists())
        self.store.load_reminders()
        self.assertEqual([item["id"] for item in json.loads(self.reminder_file.read_text())], ["original"])
        self.assertEqual(self.store.get_retention_days(), 30)
        self.assertFalse(self.store._journal_file().exists())

    def test_rollback_failure_preserves_journal_for_later_recovery(self):
        self.put_json(self.reminder_file, [self.record("original")])
        self.put_json(self.settings_file, {"retention_days": 30})
        before = self.snapshots()
        real_replace = self.store._replace_bytes
        failures = {"settings": False, "rollback": False}

        def fail_transaction_and_rollback(path, data):
            if path == self.settings_file and not failures["settings"]:
                failures["settings"] = True
                raise OSError("injected settings transaction failure")
            if path == self.reminder_file and failures["settings"] and not failures["rollback"]:
                failures["rollback"] = True
                raise OSError("injected rollback failure")
            return real_replace(path, data)

        with patch.object(self.store, "_replace_bytes", side_effect=fail_transaction_and_rollback):
            with self.assertRaisesRegex(OSError, "settings transaction") as raised:
                self.store.set_retention_days(14)
        self.assertTrue(failures["settings"])
        self.assertTrue(failures["rollback"])
        self.assertTrue(self.store._journal_file().exists())
        self.assertTrue(any("Recovery also failed" in note for note in getattr(raised.exception, "__notes__", [])))
        self.assertNotEqual(self.snapshots(), before)
        self.assertEqual(
            json.loads(self.settings_file.read_text()), {"retention_days": 30}
        )
        self.store.load_reminders()
        self.assertEqual(self.snapshots(), before)

    def test_corrupt_journal_blocks_reads_without_changing_user_data(self):
        self.put_json(self.reminder_file, [self.record("keep")])
        self.put_json(self.settings_file, {"retention_days": 30})
        before = self.snapshots()
        self.store._journal_file().write_bytes(b'{"state":"prepared"}')
        journal_bytes = self.store._journal_file().read_bytes()
        with self.assertRaises(self.store.StorageError):
            self.store.load_reminders()
        self.assertEqual(self.snapshots(), before)
        self.assertEqual(self.store._journal_file().read_bytes(), journal_bytes)

    def _signed_journal(self, files=None):
        files = files if files is not None else self.store._snapshot_files()
        return self.store._journal_payload("prepared", files)

    def _assert_invalid_journal_preserves_data(self, journal):
        self.put_json(self.reminder_file, [self.record("valid")])
        self.put_json(self.settings_file, {"retention_days": 30})
        before = self.snapshots()
        journal_bytes = json.dumps(journal).encode("utf-8")
        self.store._journal_file().write_bytes(journal_bytes)
        with self.assertRaises(self.store.StorageError):
            self.store.load_reminders()
        self.assertEqual(self.snapshots(), before)
        self.assertEqual(self.store._journal_file().read_bytes(), journal_bytes)

    def test_valid_json_journal_with_incorrect_checksum_is_rejected(self):
        journal = self._signed_journal()
        journal["sha256"] = "0" * 64
        self._assert_invalid_journal_preserves_data(journal)

    def test_journal_with_unexpected_file_keys_is_rejected(self):
        journal = self._signed_journal()
        journal["files"]["unexpected.json"] = {"existed": False, "data": None}
        journal = self.store._journal_payload("prepared", journal["files"])
        self._assert_invalid_journal_preserves_data(journal)

    def test_journal_with_unexpected_entry_keys_is_rejected(self):
        journal = self._signed_journal()
        journal["files"][self.reminder_file.name]["path"] = str(self.reminder_file)
        journal = self.store._journal_payload("prepared", journal["files"])
        self._assert_invalid_journal_preserves_data(journal)

    def test_journal_with_structurally_invalid_snapshot_is_rejected(self):
        files = self.store._snapshot_files()
        files[self.reminder_file.name] = {
            "existed": True,
            "data": base64.b64encode(b'[{"id":"missing-schema"}]').decode("ascii"),
        }
        journal = self.store._journal_payload("prepared", files)
        self._assert_invalid_journal_preserves_data(journal)

    def test_concurrent_create_waits_for_retention_transaction(self):
        created = self.record("new")
        self._assert_mutation_serializes(
            "create", lambda: self.store.create_reminder(
                "new", "", "2030-01-01T00:00:00+00:00"
            ), created_id="new"
        )

    def test_concurrent_completion_waits_for_retention_transaction(self):
        self._assert_mutation_serializes(
            "complete", lambda: self.store.complete_reminder("existing"),
            initial=[self.record("existing")], completed_id="existing"
        )

    def test_concurrent_deletion_waits_for_retention_transaction(self):
        self._assert_mutation_serializes(
            "delete", lambda: self.store.delete_reminder("existing"),
            initial=[self.record("existing")], deleted_id="existing"
        )

    def _assert_mutation_serializes(
        self, mutation_name, mutation, initial=None, created_id=None,
        completed_id=None, deleted_id=None
    ):
        self.put_json(self.reminder_file, initial or [])
        self.put_json(self.settings_file, {"retention_days": 30})
        retention_entered = threading.Event()
        mutation_attempted_lock = threading.Event()
        allow_retention_write = threading.Event()
        mutation_thread_name = f"mutation-{mutation_name}"
        real_transactional_write = self.store._transactional_write
        real_lock = self.store._STORAGE_LOCK

        class ObservableLock:
            def __enter__(inner_self):
                if threading.current_thread().name == mutation_thread_name:
                    mutation_attempted_lock.set()
                real_lock.acquire()
                return inner_self

            def __exit__(inner_self, exc_type, exc_value, traceback):
                real_lock.release()

        def hold_retention(reminders, settings):
            retention_entered.set()
            if not allow_retention_write.wait(5):
                raise AssertionError("test did not release the retention transaction")
            return real_transactional_write(reminders, settings)

        errors = []

        def run_retention():
            try:
                self.store.set_retention_days(14)
            except BaseException as error:
                errors.append(error)

        def run_mutation():
            try:
                mutation()
            except BaseException as error:
                errors.append(error)

        with patch.object(self.store, "_STORAGE_LOCK", ObservableLock()), patch.object(
            self.store, "_transactional_write", side_effect=hold_retention
        ):
            retention_thread = threading.Thread(target=run_retention, name="retention")
            mutation_thread = threading.Thread(
                target=run_mutation, name=mutation_thread_name
            )
            retention_thread.start()
            self.assertTrue(retention_entered.wait(5))
            mutation_thread.start()
            try:
                self.assertTrue(mutation_attempted_lock.wait(5))
            finally:
                allow_retention_write.set()
            retention_thread.join(5)
            mutation_thread.join(5)

        self.assertFalse(retention_thread.is_alive())
        self.assertFalse(mutation_thread.is_alive())
        self.assertEqual(errors, [])
        saved = json.loads(self.reminder_file.read_text(encoding="utf-8"))
        saved_ids = {item["id"] for item in saved}
        if created_id:
            created = next(item for item in saved if item["title"] == created_id)
            self.assertIn(created["id"], saved_ids)
        if completed_id:
            reminder = next(item for item in saved if item["id"] == completed_id)
            self.assertTrue(reminder["completed"])
            self.assertIn("completed_at", reminder)
        if deleted_id:
            self.assertNotIn(deleted_id, saved_ids)


class ReminderSettingsApiStubTests(unittest.TestCase):
    def setUp(self):
        self.saved = {}
        self.missing = object()
        names = (
            "api", "fastapi", "fastapi.responses", "fastapi.staticfiles",
            "pydantic", "memory_store",
        )
        for name in names:
            self.saved[name] = sys.modules.get(name, self.missing)
            sys.modules.pop(name, None)

        class FakeHTTPException(Exception):
            def __init__(self, status_code, detail):
                super().__init__(detail)
                self.status_code = status_code
                self.detail = detail

        class FakeFastAPI:
            def __init__(self, *args, **kwargs):
                pass

            def mount(self, *args, **kwargs):
                pass

            def __getattr__(self, name):
                if name in ("get", "post", "put", "patch", "delete"):
                    return lambda *args, **kwargs: lambda function: function
                raise AttributeError(name)

        fastapi = types.ModuleType("fastapi")
        fastapi.FastAPI = FakeFastAPI
        fastapi.HTTPException = FakeHTTPException
        staticfiles = types.ModuleType("fastapi.staticfiles")
        staticfiles.StaticFiles = lambda **kwargs: object()
        responses = types.ModuleType("fastapi.responses")
        responses.FileResponse = object
        pydantic = types.ModuleType("pydantic")
        pydantic.BaseModel = type("BaseModel", (), {})
        pydantic.Field = lambda default=None, **kwargs: default
        memory_store = types.ModuleType("memory_store")
        memory_store.find_memory = lambda *args, **kwargs: []
        memory_store.save_memory = lambda *args, **kwargs: True

        sys.modules.update({
            "fastapi": fastapi,
            "fastapi.staticfiles": staticfiles,
            "fastapi.responses": responses,
            "pydantic": pydantic,
            "memory_store": memory_store,
        })
        self.api = importlib.import_module("api")
        self.addCleanup(self.restore_modules)

    def restore_modules(self):
        for name, original in self.saved.items():
            if original is self.missing:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original

    def test_stub_invalid_retention_endpoint_returns_generic_400(self):
        with self.assertRaises(self.api.HTTPException) as raised:
            self.api.update_reminder_settings_endpoint(
                types.SimpleNamespace(retention_days=13)
            )
        self.assertEqual(raised.exception.status_code, 400)
        self.assertNotIn("/", raised.exception.detail)

    def test_stub_storage_failure_returns_generic_500_without_internal_details(self):
        secret_detail = "/private/data/reminder_settings.json injected failure"
        with patch.object(self.api, "set_retention_days", side_effect=OSError(secret_detail)):
            with self.assertRaises(self.api.HTTPException) as raised:
                self.api.update_reminder_settings_endpoint(
                    types.SimpleNamespace(retention_days=14)
                )
        self.assertEqual(raised.exception.status_code, 500)
        self.assertEqual(raised.exception.detail, "Unable to update reminder settings.")
        self.assertNotIn(secret_detail, raised.exception.detail)
        self.assertNotIn("reminder_settings.json", raised.exception.detail)

    def test_stub_settings_read_failure_returns_generic_500(self):
        secret_detail = "/private/data/reminder_settings.json read failure"
        with patch.object(self.api, "get_retention_days", side_effect=OSError(secret_detail)):
            with self.assertRaises(self.api.HTTPException) as raised:
                self.api.get_reminder_settings_endpoint()
        self.assertEqual(raised.exception.status_code, 500)
        self.assertEqual(raised.exception.detail, "Unable to access reminder settings.")
        self.assertNotIn(secret_detail, raised.exception.detail)


if __name__ == "__main__":
    unittest.main()
