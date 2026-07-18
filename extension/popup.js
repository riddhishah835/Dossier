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

  fetch("http://localhost:8000/explain", {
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