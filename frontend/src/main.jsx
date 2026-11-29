import React, { useEffect } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import "./styles.css";

// Theme initialization
const THEME_PREFERENCE_KEY = "studio_theme";

function initTheme() {
  let theme = "day";

  const savedTheme = localStorage.getItem(THEME_PREFERENCE_KEY);

  // Check localStorage first. The studio opens in the white/day theme: the owner asked for
  // light interfaces everywhere, so the OS dark-mode setting must not silently override
  // that on first load. Night and glass stay one click away (Alt+2 / Alt+3).
  if (savedTheme && ["day", "night", "glass"].includes(savedTheme)) {
    theme = savedTheme;
  }

  document.documentElement.setAttribute("data-theme", theme);

  return theme;
}

// Keyboard shortcut handler
function setupKeyboardShortcuts() {
  const handleKeyDown = (e) => {
    // Alt+1: Day theme, Alt+2: Night theme, Alt+3: Glass theme
    if (e.altKey) {
      const key = e.key;
      if (key === "1") {
        document.documentElement.setAttribute("data-theme", "day");
        localStorage.setItem(THEME_PREFERENCE_KEY, "day");
      } else if (key === "2") {
        document.documentElement.setAttribute("data-theme", "night");
        localStorage.setItem(THEME_PREFERENCE_KEY, "night");
      } else if (key === "3") {
        document.documentElement.setAttribute("data-theme", "glass");
        localStorage.setItem(THEME_PREFERENCE_KEY, "glass");
      }
    }
  };

  window.addEventListener("keydown", handleKeyDown);
  return () => window.removeEventListener("keydown", handleKeyDown);
}

// Initialize theme
const currentTheme = initTheme();
console.log(`Theme initialized: ${currentTheme}`);

// Setup keyboard shortcuts
setupKeyboardShortcuts();

// Export for use in App component
window.__studio_theme = {
  current: currentTheme,
  set: (theme) => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem(THEME_PREFERENCE_KEY, theme);
  }
};

createRoot(document.getElementById("root")).render(<App />);
