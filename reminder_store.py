
import json
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4


# File locations
DATA_DIR = Path("data")
REMINDER_FILE = DATA_DIR / "reminders.json"
SETTINGS_FILE = DATA_DIR / "reminder_settings.json"

# Supported retention periods, in days
ALLOWED_RETENTION_DAYS = (7, 14, 30, 60, 90)
DEFAULT_RETENTION_DAYS = 30


def current_time():
    """Return the current local date and time with timezone information."""
    return datetime.now().astimezone()


def load_reminders():
    """Load reminders from the JSON file."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    if not REMINDER_FILE.exists():
        REMINDER_FILE.write_text("[]", encoding="utf-8")

    with REMINDER_FILE.open("r", encoding="utf-8") as file:
        reminders = json.load(file)

    if not isinstance(reminders, list):
        raise ValueError("The reminders file must contain a JSON list.")

    return reminders


def write_reminders(reminders):
    """Save the full reminder list to the JSON file."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with REMINDER_FILE.open("w", encoding="utf-8") as file:
        json.dump(reminders, file, indent=4, ensure_ascii=False)


def get_retention_days():
    """Return the configured retention period, defaulting to 30 days."""
    if not SETTINGS_FILE.exists():
        return DEFAULT_RETENTION_DAYS

    try:
        with SETTINGS_FILE.open("r", encoding="utf-8") as file:
            settings = json.load(file)

        days = settings.get("retention_days", DEFAULT_RETENTION_DAYS)

        if type(days) is not int or days not in ALLOWED_RETENTION_DAYS:
            return DEFAULT_RETENTION_DAYS

        return days

    except (OSError, json.JSONDecodeError, AttributeError):
        return DEFAULT_RETENTION_DAYS


def set_retention_days(days):
    """Save a valid completed-reminder retention period."""
    if type(days) is not int or days not in ALLOWED_RETENTION_DAYS:
        raise ValueError(
            f"Retention must be one of {ALLOWED_RETENTION_DAYS}."
        )

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    settings = {"retention_days": days}

    with SETTINGS_FILE.open("w", encoding="utf-8") as file:
        json.dump(settings, file, indent=4)

    # Apply the new retention period immediately.
    cleanup_expired_reminders()

    return days


def create_reminder(title, details, remind_at):
    """Create and save a new reminder."""
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Reminder title cannot be empty.")

    if not isinstance(details, str):
        raise ValueError("Reminder details must be text.")

    reminder = {
        "id": str(uuid4()),
        "title": title.strip(),
        "details": details.strip(),
        "remind_at": remind_at,
        "completed": False,
        "created_at": current_time().isoformat(),
    }

    reminders = load_reminders()
    reminders.append(reminder)
    write_reminders(reminders)

    return reminder


def migrate_legacy_completed_reminders():
    """
    Give older completed reminders without a completion timestamp
    a safe starting timestamp. Existing timestamps are preserved.
    """
    reminders = load_reminders()
    changed = False
    now = current_time().isoformat()

    for reminder in reminders:
        if reminder.get("completed") and not reminder.get("completed_at"):
            reminder["completed_at"] = now
            changed = True

    if changed:
        write_reminders(reminders)

    return reminders


def cleanup_expired_reminders():
    """
    Remove completed reminders older than the configured retention period.

    Incomplete reminders are never removed by this function.
    Completed reminders with missing or invalid timestamps are preserved.
    """
    reminders = migrate_legacy_completed_reminders()
    retention_days = get_retention_days()
    cutoff = current_time() - timedelta(days=retention_days)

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

            # Normalize timezone-aware timestamps before comparison.
            if completed_time.tzinfo is None:
                remaining.append(reminder)
                continue

            if completed_time >= cutoff:
                remaining.append(reminder)

        except (ValueError, TypeError):
            # Preserve records with invalid timestamps instead of deleting them.
            remaining.append(reminder)

    if len(remaining) != len(reminders):
        write_reminders(remaining)

    return remaining


def get_reminders():
    """Return reminders ordered by scheduled date and time."""
    reminders = cleanup_expired_reminders()

    return sorted(
        reminders,
        key=lambda reminder: reminder.get("remind_at", ""),
    )


def complete_reminder(reminder_id):
    """Mark a reminder as completed and record the completion time."""
    reminders = load_reminders()

    for reminder in reminders:
        if reminder.get("id") == reminder_id:
            if not reminder.get("completed", False):
                reminder["completed"] = True
                reminder["completed_at"] = current_time().isoformat()

                write_reminders(reminders)

            return reminder

    return None


def delete_reminder(reminder_id):
    """Delete a reminder by its ID."""
    reminders = load_reminders()

    remaining = [
        reminder
        for reminder in reminders
        if reminder.get("id") != reminder_id
    ]

    if len(remaining) == len(reminders):
        return False

    write_reminders(remaining)
    return True
