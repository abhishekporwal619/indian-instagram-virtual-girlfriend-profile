import React, { useEffect } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import "./styles.css";

// Theme initialization
const THEME_PREFERENCE_KEY = "studio_theme";

function initTheme() {
  let theme = "day";

  // Check localStorage first
  const savedTheme = localStorage.getItem(THEME_PREFERENCE_KEY);
  if (savedTheme && ["day", "night", "glass"].includes(savedTheme)) {
    theme = savedTheme;
  } else {
    // Respect prefers-color-scheme on first load, but default to day
    const mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
    if (mediaQuery.matches) {
      theme = "night";
    }
  }

  // Set theme on document
  document.documentElement.setAttribute("data-theme", theme);

  // Listen for system preference changes
  mediaQuery.addEventListener("change", (e) => {
    // Only auto-switch if no user preference is set
    if (!localStorage.getItem(THEME_PREFERENCE_KEY)) {
      const newTheme = e.matches ? "night" : "day";
      document.documentElement.setAttribute("data-theme", newTheme);
    }
  });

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
