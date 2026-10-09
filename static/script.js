// Find the elements on our webpage
const saveForm = document.getElementById("save-form");
const memoryInput = document.getElementById("memory-input");
const saveMessage = document.getElementById("save-message");

const searchForm = document.getElementById("search-form");
const searchInput = document.getElementById("search-input");
const searchResults = document.getElementById("search-results");

// Show a message to the user
function showMessage(element, message, type) {
    element.textContent = message;
    element.className = `message ${type}`;
}

// Save a memory
saveForm.addEventListener("submit", async function (event) {
    event.preventDefault();

    const text = memoryInput.value.trim();

    if (!text) {
        showMessage(saveMessage, "Please enter a memory first.", "error");
        return;
    }

    const button = saveForm.querySelector("button");
    button.disabled = true;
    button.textContent = "Saving...";

    try {
        const response = await fetch("/memories", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({ text: text })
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
        showMessage(
            saveMessage,
            `Something went wrong: ${error.message}`,
            "error"
        );
    } finally {
        button.disabled = false;
        button.textContent = "Save Memory";
    }
});

// Search saved memories
searchForm.addEventListener("submit", async function (event) {
    event.preventDefault();

    const question = searchInput.value.trim();

    if (!question) {
        searchResults.textContent = "Please enter a question.";
        return;
    }

    const button = searchForm.querySelector("button");
    button.disabled = true;
    button.textContent = "Searching...";
    searchResults.textContent = "Searching your memories...";

    try {
        const response = await fetch("/search", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                question: question,
                limit: 3
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || "Could not search memories.");
        }

        searchResults.replaceChildren();

        if (data.results.length === 0) {
            searchResults.textContent = "You haven't saved any memories yet.";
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
        button.textContent = "Search Memories";
    }
});
app.mount("/static", StaticFiles(directory="static"), name="static")