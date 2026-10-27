// ==========================================
// 1. COMMON MESSAGE HELPER
// ==========================================

function showMessage(element, message, type) {
    element.textContent = message;
    element.className = `message ${type}`;
}


// ==========================================
// 2. SAVE A MEMORY
// ==========================================

const saveForm = document.getElementById("save-form");
const memoryInput = document.getElementById("memory-input");
const saveMessage = document.getElementById("save-message");

saveForm.addEventListener("submit", async function (event) {
    event.preventDefault();

    const text = memoryInput.value.trim();

    if (!text) {
        showMessage(saveMessage, "Please enter a memory first.", "error");
        return;
    }

    const button = saveForm.querySelector('button[type="submit"]');
    button.disabled = true;
    button.textContent = "Saving...";

    try {
        const response = await fetch("/memories", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || "Could not save this memory.");
        }

        if (data.saved) {
            showMessage(saveMessage, "Memory saved successfully!", "success");
            memoryInput.value = "";
        } else {
            showMessage(saveMessage, "You've already saved this memory.", "error");
        }
    } catch (error) {
        showMessage(saveMessage, `Something went wrong: ${error.message}`, "error");
    } finally {
        button.disabled = false;
        button.textContent = "Save memory →";
    }
});


// ==========================================
// 3. SEARCH SAVED MEMORIES
// ==========================================

const searchForm = document.getElementById("search-form");
const searchInput = document.getElementById("search-input");
const searchResults = document.getElementById("search-results");

searchForm.addEventListener("submit", async function (event) {
    event.preventDefault();

    const question = searchInput.value.trim();

    if (!question) {
        searchResults.textContent = "Please enter a question.";
        return;
    }

    const button = searchForm.querySelector('button[type="submit"]');
    button.disabled = true;
    button.textContent = "Searching...";
    searchResults.textContent = "Searching your memories...";

    try {
        const response = await fetch("/search", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ question, limit: 3 })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || "Could not search memories.");
        }

        searchResults.replaceChildren();

        if (data.results.length === 0) {
            searchResults.textContent = "No matching memories found.";
            return;
        }

        data.results.forEach(function (result) {
            const card = document.createElement("article");
            card.className = "result-card";

            const memoryText = document.createElement("p");
            memoryText.textContent = result.text;

            const score = document.createElement("p");
            score.className = "result-score";
            score.textContent =
                `Similarity score: ${Number(result.score).toFixed(2)}`;

            card.append(memoryText, score);
            searchResults.appendChild(card);
        });
    } catch (error) {
        searchResults.textContent = `Something went wrong: ${error.message}`;
    } finally {
        button.disabled = false;
        button.textContent = "Search";
    }
});


// ==========================================
// 4. CREATE A REMINDER
// ==========================================

const reminderForm = document.getElementById("reminder-form");
const reminderTitle = document.getElementById("reminder-title");
const reminderDetails = document.getElementById("reminder-details");
const reminderDate = document.getElementById("reminder-date");
const reminderMessage = document.getElementById("reminder-message");

reminderForm.addEventListener("submit", async function (event) {
    event.preventDefault();

    const title = reminderTitle.value.trim();
    const details = reminderDetails.value.trim();
    const localDate = reminderDate.value;

    if (!title || !localDate) {
        showMessage(
            reminderMessage,
            "Please enter a title and choose a date and time.",
            "error"
        );
        return;
    }

    const selectedDate = new Date(localDate);

    if (Number.isNaN(selectedDate.getTime())) {
        showMessage(reminderMessage, "Please choose a valid date and time.", "error");
        return;
    }

    if (selectedDate <= new Date()) {
        showMessage(reminderMessage, "Choose a date and time in the future.", "error");
        return;
    }

    const button = reminderForm.querySelector('button[type="submit"]');
    button.disabled = true;
    button.textContent = "Creating...";

    try {
        const response = await fetch("/reminders", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                title,
                details,
                remind_at: selectedDate.toISOString()
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || "Could not create the reminder.");
        }

        showMessage(reminderMessage, "Reminder created successfully!", "success");
        reminderForm.reset();
        setMinimumReminderDate();

        await loadReminders();
    } catch (error) {
        showMessage(
            reminderMessage,
            `Could not create reminder: ${error.message}`,
            "error"
        );
    } finally {
        button.disabled = false;
        button.textContent = "Create reminder +";
    }
});


// ==========================================
// 5. LOAD AND DISPLAY REMINDERS
// ==========================================

const reminderList = document.getElementById("reminder-list");
const completedReminderList =
    document.getElementById("completed-reminder-list");
const refreshRemindersButton =
    document.getElementById("refresh-reminders");


function formatReminderDate(value) {
    const parsedDate = new Date(value);

    return Number.isNaN(parsedDate.getTime())
        ? value
        : parsedDate.toLocaleString();
}


function createReminderCard(reminder, isCompleted) {
    const card = document.createElement("article");
    card.className = "reminder-card";

    if (isCompleted) {
        card.classList.add("completed");
    }

    const title = document.createElement("h4");
    title.textContent = reminder.title;

    const date = document.createElement("p");
    date.className = "reminder-date";
    date.textContent =
        `Scheduled: ${formatReminderDate(reminder.remind_at)}`;

    card.append(title, date);

    if (reminder.details) {
        const details = document.createElement("p");
        details.className = "reminder-details";
        details.textContent = reminder.details;
        card.appendChild(details);
    }

    const status = document.createElement("p");
    status.className = "reminder-status";
    status.textContent = isCompleted ? "Completed" : "Upcoming";
    card.appendChild(status);

    if (isCompleted && reminder.completed_at) {
        const completedDate = document.createElement("p");
        completedDate.className = "reminder-date";
        completedDate.textContent =
            `Finished: ${formatReminderDate(reminder.completed_at)}`;
        card.appendChild(completedDate);
    }

    const actions = document.createElement("div");
    actions.className = "reminder-actions";

    if (!isCompleted) {
        const completeButton = document.createElement("button");
        completeButton.type = "button";
        completeButton.className = "text-button";
        completeButton.textContent = "Mark complete";

        completeButton.addEventListener("click", async function () {
            completeButton.disabled = true;

            await updateReminder(
                `/reminders/${encodeURIComponent(reminder.id)}/complete`,
                "PATCH"
            );
        });

        actions.appendChild(completeButton);
    }

    const deleteButton = document.createElement("button");
    deleteButton.type = "button";
    deleteButton.className = "text-button delete-button";
    deleteButton.textContent = "Delete";

    deleteButton.addEventListener("click", async function () {
        const confirmed = window.confirm(
            `Permanently delete the reminder "${reminder.title}"?`
        );

        if (confirmed) {
            deleteButton.disabled = true;

            await updateReminder(
                `/reminders/${encodeURIComponent(reminder.id)}`,
                "DELETE"
            );
        }
    });

    actions.appendChild(deleteButton);
    card.appendChild(actions);

    return card;
}


function displayReminderGroup(container, reminders, emptyMessage) {
    container.replaceChildren();

    if (reminders.length === 0) {
        const empty = document.createElement("p");
        empty.className = "empty-state";
        empty.textContent = emptyMessage;
        container.appendChild(empty);
        return;
    }

    reminders.forEach(function (reminder) {
        container.appendChild(
            createReminderCard(reminder, Boolean(reminder.completed))
        );
    });
}


async function loadReminders() {
    reminderList.textContent = "Loading reminders...";
    completedReminderList.textContent = "Loading archive...";

    try {
        const response = await fetch("/reminders");
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || "Could not load reminders.");
        }

        const upcoming = data.reminders.filter(
            reminder => !reminder.completed
        );

        const completed = data.reminders.filter(
            reminder => Boolean(reminder.completed)
        );

        displayReminderGroup(
            reminderList,
            upcoming,
            "No upcoming reminders. Create one above."
        );

        displayReminderGroup(
            completedReminderList,
            completed,
            "No completed reminders yet."
        );
    } catch (error) {
        reminderList.replaceChildren();
        completedReminderList.replaceChildren();

        const errorMessage = document.createElement("p");
        errorMessage.className = "empty-state";
        errorMessage.textContent =
            `Could not load reminders: ${error.message}`;
        reminderList.appendChild(errorMessage);

        const archiveError = document.createElement("p");
        archiveError.className = "empty-state";
        archiveError.textContent =
            "The completed archive could not be loaded.";
        completedReminderList.appendChild(archiveError);
    }
}

// ==========================================
// 6. COMPLETE OR DELETE A REMINDER
// ==========================================

async function updateReminder(url, method) {
    try {
        const response = await fetch(url, { method });
        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || "Could not update the reminder.");
        }

        await loadReminders();
    } catch (error) {
        window.alert(`Reminder update failed: ${error.message}`);
    }
}


// ==========================================
// 7. REFRESH BUTTON
// ==========================================

refreshRemindersButton.addEventListener("click", loadReminders);


// ==========================================
// 8. ARCHIVE RETENTION SETTINGS
// ==========================================

const retentionDaysSelect = document.getElementById("retention-days");
const saveRetentionButton =
    document.getElementById("save-retention-settings");
const retentionMessage = document.getElementById("retention-message");

const allowedRetentionDays = [7, 14, 30, 60, 90];
let currentRetentionDays = 30;


async function loadRetentionSettings() {
    try {
        const response = await fetch("/reminder-settings");
        const data = await response.json();

        if (!response.ok) {
            throw new Error(
                data.detail || "Could not load archive settings."
            );
        }

        const savedDays = Number(data.retention_days);

        if (!allowedRetentionDays.includes(savedDays)) {
            throw new Error("The server returned an unsupported retention period.");
        }

        currentRetentionDays = savedDays;
        retentionDaysSelect.value = String(savedDays);

        showMessage(
            retentionMessage,
            `Your archive currently keeps completed reminders for ${savedDays} days.`,
            "success"
        );
    } catch (error) {
        showMessage(
            retentionMessage,
            `Could not load archive settings: ${error.message}`,
            "error"
        );
    }
}


saveRetentionButton.addEventListener("click", async function () {
    const selectedDays = Number(retentionDaysSelect.value);

    if (!allowedRetentionDays.includes(selectedDays)) {
        showMessage(
            retentionMessage,
            "Please choose one of the available retention periods.",
            "error"
        );
        return;
    }

    if (selectedDays < currentRetentionDays) {
        const confirmed = window.confirm(
            `You are changing archive retention from ${currentRetentionDays} days to ${selectedDays} days.\n\n` +
            "Completed reminders older than the new period may be permanently deleted. " +
            "This cannot be undone. Do you want to continue?"
        );

        if (!confirmed) {
            retentionDaysSelect.value = String(currentRetentionDays);
            showMessage(
                retentionMessage,
                "Your existing archive setting has been kept.",
                "success"
            );
            return;
        }
    }

    saveRetentionButton.disabled = true;
    saveRetentionButton.textContent = "Saving...";

    try {
        const response = await fetch("/reminder-settings", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ retention_days: selectedDays })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(
                data.detail || "Could not save archive settings."
            );
        }

        currentRetentionDays = Number(data.retention_days);
        retentionDaysSelect.value = String(currentRetentionDays);

        showMessage(
            retentionMessage,
            `Archive settings saved. Completed reminders are kept for ${currentRetentionDays} days.`,
            "success"
        );

        await loadReminders();
    } catch (error) {
        retentionDaysSelect.value = String(currentRetentionDays);

        showMessage(
            retentionMessage,
            `Could not save archive settings: ${error.message}`,
            "error"
        );
    } finally {
        saveRetentionButton.disabled = false;
        saveRetentionButton.textContent = "Save archive settings";
    }
});


// ==========================================
// 8. VOICE INPUT FOR MEMORIES
// ==========================================

const voiceButton = document.getElementById("voice-button");
const voiceButtonLabel = document.getElementById("voice-button-label");
const voiceStatus = document.getElementById("voice-status");

let recognition = null;

voiceButton.addEventListener("click", function () {
    const SpeechRecognition =
        window.SpeechRecognition || window.webkitSpeechRecognition;

    if (!SpeechRecognition) {
        voiceStatus.textContent =
            "Voice input is not supported in this browser. Please type instead.";
        return;
    }

    if (recognition) {
        recognition.stop();
        return;
    }

    recognition = new SpeechRecognition();
    recognition.lang = "en-NG";
    recognition.interimResults = false;
    recognition.continuous = false;

    recognition.onstart = function () {
        voiceButtonLabel.textContent = "Listening...";
        voiceStatus.textContent = "Speak clearly. Your words will appear above.";
    };

    recognition.onresult = function (event) {
        const transcript = event.results[0][0].transcript;

        memoryInput.value = memoryInput.value.trim()
            ? `${memoryInput.value.trim()} ${transcript}`
            : transcript;

        voiceStatus.textContent =
            "Speech captured. Review it, then save your memory.";
    };

    recognition.onerror = function (event) {
        voiceStatus.textContent =
            `Voice input error: ${event.error}. You can type your memory instead.`;
    };

    recognition.onend = function () {
        recognition = null;
        voiceButtonLabel.textContent = "Speak a memory";
    };

    recognition.start();
});


// ==========================================
// 9. TEST DESKTOP NOTIFICATIONS
// ==========================================

const testNotificationButton =
    document.getElementById("test-notification");

const notificationStatus =
    document.getElementById("notification-status");

testNotificationButton.addEventListener("click", async function () {
    if (!("Notification" in window)) {
        showMessage(
            notificationStatus,
            "Your browser does not support desktop notifications.",
            "error"
        );
        return;
    }

    try {
        let permission = Notification.permission;

        if (permission === "default") {
            permission = await Notification.requestPermission();
        }

        if (permission !== "granted") {
            showMessage(
                notificationStatus,
                "Notifications are blocked. Allow them in your browser's site settings, then try again.",
                "error"
            );
            return;
        }

        const notification = new Notification("Never-Forget", {
            body: "Desktop notifications are working! We'll help you remember what matters.",
            icon: "/static/favicon.ico",
            tag: "never-forget-test"
        });

        notification.onclick = function () {
            window.focus();
            notification.close();
        };

        showMessage(
            notificationStatus,
            "Test notification sent. Check your Ubuntu desktop.",
            "success"
        );
    } catch (error) {
        showMessage(
            notificationStatus,
            `Could not show notification: ${error.message}`,
            "error"
        );
    }
});


// ==========================================
// 10. INITIAL PAGE SETUP
// ==========================================

function setMinimumReminderDate() {
    const now = new Date();
    now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
    reminderDate.min = now.toISOString().slice(0, 16);
}

setMinimumReminderDate();
loadReminders();
loadRetentionSettings();
