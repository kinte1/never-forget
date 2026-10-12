
import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4


REMINDER_FILE = Path("data/reminders.json")


def load_reminders():
    """Load reminders from the JSON file."""
    REMINDER_FILE.parent.mkdir(parents=True, exist_ok=True)

    if not REMINDER_FILE.exists():
        REMINDER_FILE.write_text("[]", encoding="utf-8")

    with REMINDER_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)


def write_reminders(reminders):
    """Save the full reminder list to the JSON file."""
    REMINDER_FILE.parent.mkdir(parents=True, exist_ok=True)

    with REMINDER_FILE.open("w", encoding="utf-8") as file:
        json.dump(reminders, file, indent=4)


def create_reminder(title, details, remind_at):
    """Create and save a new reminder."""
    reminder = {
        "id": str(uuid4()),
        "title": title.strip(),
        "details": details.strip(),
        "remind_at": remind_at,
        "completed": False,
        "created_at": datetime.now().astimezone().isoformat(),
    }

    reminders = load_reminders()
    reminders.append(reminder)
    write_reminders(reminders)

    return reminder


def get_reminders():
    """Return reminders ordered by scheduled date and time."""
    reminders = load_reminders()

    return sorted(
        reminders,
        key=lambda reminder: reminder["remind_at"],
    )


def complete_reminder(reminder_id):
    """Mark a reminder as completed."""
    reminders = load_reminders()

    for reminder in reminders:
        if reminder["id"] == reminder_id:
            reminder["completed"] = True
            write_reminders(reminders)
            return reminder

    return None


def delete_reminder(reminder_id):
    """Delete a reminder by its ID."""
    reminders = load_reminders()

    remaining = [
        reminder
        for reminder in reminders
        if reminder["id"] != reminder_id
    ]

    if len(remaining) == len(reminders):
        return False

    write_reminders(remaining)
    return True
