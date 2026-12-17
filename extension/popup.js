// Load backend URL from storage (with fallback to localhost)
let BACKEND_URL = "http://localhost:8000";

chrome.storage.sync.get(["backendUrl"], (data) => {
  if (data.backendUrl) {
    BACKEND_URL = data.backendUrl;
  }
});

// Load any previously saved session for this popup session.
// chrome.storage.local.get returns its result via a callback, not a
// normal return value - this is because reading storage is itself an
// async operation, same reasoning as await file.read() on your backend.
chrome.storage.local.get(["dossierSessionId", "dossierFilename"], (data) => {
  if (data.dossierSessionId) {
    document.getElementById("pdfStatus").innerText =
      `LOADED: ${data.dossierFilename}`;
  }
});

document.getElementById("pdfInput").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;

  document.getElementById("pdfStatus").innerText = "INDEXING...";

  // FormData is the browser's built-in way to build a multipart/form-data
  // request - the same format curl's -F flag builds. This is how we send
  // an actual file over HTTP from JavaScript.
  const formData = new FormData();
  formData.append("file", file);

  try {
    const res = await fetch(`${BACKEND_URL}/upload`, {
      method: "POST",
      body: formData,
    });
    const data = await res.json();

    // Save the session_id persistently, so it survives the popup closing.
    chrome.storage.local.set({
      dossierSessionId: data.session_id,
      dossierFilename: data.filename,
    });

    document.getElementById("pdfStatus").innerText =
      `LOADED: ${data.filename} (${data.chunk_count} chunks)`;
  } catch (err) {
    document.getElementById("pdfStatus").innerText = "UPLOAD FAILED";
  }
});

document.getElementById("askBtn").addEventListener("click", () => {
  const question = document.getElementById("questionInput").value;
  if (!question.trim()) return;

  chrome.storage.local.get(["dossierSessionId"], async (data) => {
    if (!data.dossierSessionId) {
      document.getElementById("chatLog").innerText = "NO DOCUMENT LOADED";
      return;
    }

    const chatLog = document.getElementById("chatLog");
    chatLog.innerText += `\nYou: ${question}\n`;

    try {
      const res = await fetch(`${BACKEND_URL}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: question,
          session_id: data.dossierSessionId,
        }),
      });
      const result = await res.json();
      chatLog.innerText += `Assistant: ${result.answer}\n`;
    } catch (err) {
      chatLog.innerText += "Error: could not reach backend.\n";
    }

    document.getElementById("questionInput").value = "";
  });
});
// This runs the moment the popup opens.
// chrome.tabs.query asks Chrome: "give me info about the currently active tab."
chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
  const currentTab = tabs[0];

  // chrome.scripting.executeScript runs a small function INSIDE the actual
  // webpage you're looking at - not inside the popup. This is necessary
  // because the popup has no access to the page's content by default; we
  // have to explicitly ask Chrome to run code in that page's context.
  chrome.scripting.executeScript(
    {
      target: { tabId: currentTab.id },
      func: () => window.getSelection().toString(),
    },
    (results) => {
      // results is an array (one entry per frame the script ran in) -
      // we only care about the first one, [0], and its .result field,
      // which holds whatever our injected function returned.
      const selected = results[0].result;

      if (selected && selected.trim().length > 0) {
        document.getElementById("selectedText").innerText = selected;
      } else {
        document.getElementById("selectedText").innerText = "No text selected.";
      }
    }
  );
});

// Wire up the button.
document.getElementById("explainBtn").addEventListener("click", () => {
  const text = document.getElementById("selectedText").innerText;
  document.getElementById("answer").innerText = "Thinking...";

  fetch(`${BACKEND_URL}/explain`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: text }),
  })
    .then((res) => res.json())
    .then((data) => {
      document.getElementById("answer").innerText = data.answer;
    })
    .catch((err) => {
      document.getElementById("answer").innerText = "Error: could not reach backend.";
    });
});

// Backend URL settings
document.getElementById("saveBackendUrl").addEventListener("click", () => {
  const url = document.getElementById("backendUrlInput").value.trim();
  if (!url) return;

  chrome.storage.sync.set({ backendUrl: url }, () => {
    BACKEND_URL = url;
    alert("Backend URL saved!");
  });
});

// Load saved backend URL into input
chrome.storage.sync.get(["backendUrl"], (data) => {
  if (data.backendUrl) {
    document.getElementById("backendUrlInput").value = data.backendUrl;
  }
});