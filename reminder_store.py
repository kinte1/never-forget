import base64
from contextlib import contextmanager
import hashlib
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
from threading import RLock
from uuid import uuid4


# File locations
DATA_DIR = Path("data")
REMINDER_FILE = DATA_DIR / "reminders.json"
SETTINGS_FILE = DATA_DIR / "reminder_settings.json"

# Supported retention periods, in days
ALLOWED_RETENTION_DAYS = (7, 14, 30, 60, 90)
DEFAULT_RETENTION_DAYS = 30

# This lock coordinates threads using this module in one Python process. It
# does not coordinate multiple server processes or external file writers.
_STORAGE_LOCK = RLock()
_JOURNAL_VERSION = 1


class StorageError(RuntimeError):
    """Persistent data could not be read or safely recovered."""


class InvalidRetentionValue(ValueError):
    """A caller supplied an unsupported retention period."""


class InvalidStoredData(StorageError):
    """A persistent JSON file is malformed or has an invalid structure."""


def current_time():
    """Return the current local date and time with timezone information."""
    return datetime.now().astimezone()


def _journal_file():
    return REMINDER_FILE.parent / ".reminder_transaction.json"


def _fsync_directory(directory):
    """Persist directory entry changes where the platform supports it."""
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _temporary_path(target):
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
    )
    os.close(descriptor)
    return Path(name)


def _cleanup_temporary_file(temporary):
    temporary.unlink(missing_ok=True)


def _replace_bytes(target, data):
    """Atomically replace one file with durable bytes in its directory."""
    temporary = _temporary_path(target)
    try:
        with temporary.open("wb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, target)
        _fsync_directory(target.parent)
    finally:
        try:
            _cleanup_temporary_file(temporary)
        except OSError:
            # A leftover uniquely named temporary file is harmless. Do not
            # hide a write/replace failure with a cleanup failure.
            pass


def _canonical_json(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _journal_payload(state, files):
    body = {"version": _JOURNAL_VERSION, "state": state, "files": files}
    return {**body, "sha256": hashlib.sha256(_canonical_json(body)).hexdigest()}


def _write_journal(state, files):
    journal = _journal_file()
    encoded = json.dumps(
        _journal_payload(state, files), sort_keys=True, indent=2
    ).encode("utf-8")
    _replace_bytes(journal, encoded)


def _decode_journal(raw):
    try:
        journal = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise StorageError("The reminder recovery journal is invalid.") from error

    if not isinstance(journal, dict):
        raise StorageError("The reminder recovery journal is invalid.")
    if set(journal) != {"version", "state", "files", "sha256"}:
        raise StorageError("The reminder recovery journal is invalid.")
    body = {key: journal[key] for key in ("version", "state", "files")}
    expected = hashlib.sha256(_canonical_json(body)).hexdigest()
    if (
        type(journal["version"]) is not int
        or journal["version"] != _JOURNAL_VERSION
        or not isinstance(journal["sha256"], str)
        or journal["sha256"] != expected
    ):
        raise StorageError("The reminder recovery journal is invalid.")
    if journal["state"] not in ("prepared", "committed"):
        raise StorageError("The reminder recovery journal is invalid.")

    files = journal["files"]
    expected_names = {REMINDER_FILE.name, SETTINGS_FILE.name}
    if not isinstance(files, dict) or set(files) != expected_names:
        raise StorageError("The reminder recovery journal is invalid.")
    for entry_name, entry in files.items():
        if not isinstance(entry, dict) or set(entry) != {"existed", "data"}:
            raise StorageError("The reminder recovery journal is invalid.")
        if type(entry["existed"]) is not bool:
            raise StorageError("The reminder recovery journal is invalid.")
        if entry["existed"]:
            if not isinstance(entry["data"], str):
                raise StorageError("The reminder recovery journal is invalid.")
            try:
                snapshot = base64.b64decode(entry["data"], validate=True)
                decoded = json.loads(snapshot.decode("utf-8"))
                if entry_name == REMINDER_FILE.name:
                    _validate_reminders(decoded)
                else:
                    _validate_settings(decoded)
            except (ValueError, UnicodeDecodeError, json.JSONDecodeError,
                    base64.binascii.Error, InvalidStoredData) as error:
                raise StorageError(
                    "The reminder recovery journal is invalid."
                ) from error
        elif entry["data"] is not None:
            raise StorageError("The reminder recovery journal is invalid.")
    return journal


def _snapshot_files():
    snapshots = {}
    for path in (REMINDER_FILE, SETTINGS_FILE):
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            snapshots[path.name] = {"existed": False, "data": None}
        else:
            snapshots[path.name] = {
                "existed": True,
                "data": base64.b64encode(raw).decode("ascii"),
            }
    return snapshots


def _restore_snapshots(files):
    for path in (REMINDER_FILE, SETTINGS_FILE):
        entry = files[path.name]
        if entry["existed"]:
            _replace_bytes(path, base64.b64decode(entry["data"], validate=True))
        else:
            path.unlink(missing_ok=True)
            _fsync_directory(path.parent)


def _recover_transaction():
    journal = _journal_file()
    try:
        raw = journal.read_bytes()
    except FileNotFoundError:
        return

    record = _decode_journal(raw)
    if record["state"] == "prepared":
        # Repeating these exact restorations is safe if recovery is interrupted.
        _restore_snapshots(record["files"])

    # A committed journal means both data replacements were durably completed.
    # For a prepared journal, both original snapshots have now been restored.
    journal.unlink()
    _fsync_directory(journal.parent)


@contextmanager
def _synchronized():
    with _STORAGE_LOCK:
        REMINDER_FILE.parent.mkdir(parents=True, exist_ok=True)
        _recover_transaction()
        yield


def _load_json(path, description):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise InvalidStoredData(f"The {description} file is invalid.") from error


def _validate_reminders(reminders):
    required_types = {
        "id": str,
        "title": str,
        "details": str,
        "remind_at": str,
        "completed": bool,
        "created_at": str,
    }
    if not isinstance(reminders, list):
        raise InvalidStoredData("The reminders file has an invalid structure.")
    for reminder in reminders:
        if not isinstance(reminder, dict) or any(
            field not in reminder or type(reminder[field]) is not expected_type
            for field, expected_type in required_types.items()
        ):
            raise InvalidStoredData("The reminders file has an invalid structure.")
        if "completed_at" in reminder and type(reminder["completed_at"]) is not str:
            raise InvalidStoredData("The reminders file has an invalid structure.")


def _validate_settings(settings):
    if not isinstance(settings, dict):
        raise InvalidStoredData("The settings file has an invalid structure.")
    days = settings.get("retention_days", DEFAULT_RETENTION_DAYS)
    if type(days) is not int or days not in ALLOWED_RETENTION_DAYS:
        raise InvalidStoredData("The settings file has an invalid structure.")


def _load_reminders_unlocked(create_missing=True):
    try:
        reminders = _load_json(REMINDER_FILE, "reminders")
    except FileNotFoundError:
        if not create_missing:
            return []
        _replace_bytes(REMINDER_FILE, b"[]")
        return []
    _validate_reminders(reminders)
    return reminders


def _load_settings_unlocked():
    try:
        settings = _load_json(SETTINGS_FILE, "settings")
    except FileNotFoundError:
        return {"retention_days": DEFAULT_RETENTION_DAYS}
    _validate_settings(settings)
    return {"retention_days": settings.get("retention_days", DEFAULT_RETENTION_DAYS)}


def _write_reminders_unlocked(reminders):
    _validate_reminders(reminders)
    encoded = json.dumps(
        reminders, indent=4, ensure_ascii=False
    ).encode("utf-8")
    _replace_bytes(REMINDER_FILE, encoded)


def _cleanup_list(reminders, retention_days, now=None):
    now = now or current_time()
    changed = False
    for reminder in reminders:
        if reminder.get("completed") and not reminder.get("completed_at"):
            reminder["completed_at"] = now.isoformat()
            changed = True

    cutoff = now - timedelta(days=retention_days)
    remaining = []
    for reminder in reminders:
        if not reminder.get("completed"):
            remaining.append(reminder)
            continue
        completed_at = reminder.get("completed_at")
        if not completed_at:
            remaining.append(reminder)
            continue
        try:
            completed_time = datetime.fromisoformat(completed_at)
            if completed_time.tzinfo is None or completed_time >= cutoff:
                remaining.append(reminder)
        except (ValueError, TypeError):
            remaining.append(reminder)
    return remaining, changed or len(remaining) != len(reminders)


def _transactional_write(reminders, settings):
    snapshots = _snapshot_files()
    _write_journal("prepared", snapshots)
    try:
        _write_reminders_unlocked(reminders)
        settings_bytes = json.dumps(settings, indent=4).encode("utf-8")
        _replace_bytes(SETTINGS_FILE, settings_bytes)
        _write_journal("committed", snapshots)
    except BaseException as operation_error:
        try:
            _recover_transaction()
        except BaseException as recovery_error:
            if hasattr(operation_error, "add_note"):
                operation_error.add_note(
                    "Recovery also failed; the journal was retained for retry."
                )
            # Keep the operation failure as the raised exception. Its cause is
            # retained for internal diagnostics and the recovery journal stays.
            raise operation_error from recovery_error
        raise
    # If journal cleanup fails after the committed marker is durable, leave it
    # for the next operation to clean. That next operation recognizes commit.
    try:
        journal = _journal_file()
        journal.unlink(missing_ok=True)
        _fsync_directory(journal.parent)
    except OSError:
        pass


def load_reminders():
    """Load reminders, recovering an interrupted storage transaction first."""
    with _synchronized():
        return _load_reminders_unlocked()


def write_reminders(reminders):
    """Save the full reminder list atomically after validating its structure."""
    with _synchronized():
        _write_reminders_unlocked(reminders)


def get_retention_days():
    """Return the configured retention period or its default when absent."""
    with _synchronized():
        return _load_settings_unlocked()["retention_days"]


def set_retention_days(days):
    """Update settings and expired reminders as one recoverable transaction."""
    if type(days) is not int or days not in ALLOWED_RETENTION_DAYS:
        raise InvalidRetentionValue(
            f"Retention must be one of {ALLOWED_RETENTION_DAYS}."
        )

    with _synchronized():
        # Fully validate both existing files before writing a journal or data.
        reminders = _load_reminders_unlocked(create_missing=False)
        _load_settings_unlocked()
        remaining, _ = _cleanup_list(reminders, days)
        _transactional_write(remaining, {"retention_days": days})
    return days


def create_reminder(title, details, remind_at):
    """Create and save a new reminder without racing another mutation."""
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Reminder title cannot be empty.")
    if not isinstance(details, str):
        raise ValueError("Reminder details must be text.")

    with _synchronized():
        reminder = {
            "id": str(uuid4()),
            "title": title.strip(),
            "details": details.strip(),
            "remind_at": remind_at,
            "completed": False,
            "created_at": current_time().isoformat(),
        }
        reminders = _load_reminders_unlocked()
        reminders.append(reminder)
        _write_reminders_unlocked(reminders)
        return reminder


def migrate_legacy_completed_reminders():
    """Add timestamps to legacy completed reminders while preserving records."""
    with _synchronized():
        reminders = _load_reminders_unlocked()
        changed = False
        now = current_time().isoformat()
        for reminder in reminders:
            if reminder.get("completed") and not reminder.get("completed_at"):
                reminder["completed_at"] = now
                changed = True
        if changed:
            _write_reminders_unlocked(reminders)
        return reminders


def cleanup_expired_reminders():
    """Remove old completed reminders; preserve active or invalid-timestamp rows."""
    with _synchronized():
        reminders = _load_reminders_unlocked()
        retention_days = _load_settings_unlocked()["retention_days"]
        remaining, changed = _cleanup_list(reminders, retention_days)
        if changed:
            _write_reminders_unlocked(remaining)
        return remaining


def get_reminders():
    """Return reminders ordered by scheduled date and time."""
    with _synchronized():
        reminders = _load_reminders_unlocked()
        retention_days = _load_settings_unlocked()["retention_days"]
        remaining, changed = _cleanup_list(reminders, retention_days)
        if changed:
            _write_reminders_unlocked(remaining)
        return sorted(remaining, key=lambda reminder: reminder.get("remind_at", ""))


def complete_reminder(reminder_id):
    """Mark a reminder as completed and record the completion time."""
    with _synchronized():
        reminders = _load_reminders_unlocked()
        for reminder in reminders:
            if reminder.get("id") == reminder_id:
                if not reminder.get("completed", False):
                    reminder["completed"] = True
                    reminder["completed_at"] = current_time().isoformat()
                    _write_reminders_unlocked(reminders)
                return reminder
        return None


def delete_reminder(reminder_id):
    """Delete a reminder by its ID."""
    with _synchronized():
        reminders = _load_reminders_unlocked()
        remaining = [
            reminder for reminder in reminders
            if reminder.get("id") != reminder_id
        ]
        if len(remaining) == len(reminders):
            return False
        _write_reminders_unlocked(remaining)
        return True
