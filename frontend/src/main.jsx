import React, { useEffect } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import "./styles.css";

// Theme initialization
const THEME_PREFERENCE_KEY = "studio_theme";
const VALID_THEMES = ["day", "night", "glass"];

// One place writes the DOM attribute, storage and the live label so the theme
// switcher can never say "day" while the page is actually night (a bug the old
// keyboard shortcuts had).
function applyTheme(theme) {
  if (!VALID_THEMES.includes(theme)) return;
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem(THEME_PREFERENCE_KEY, theme);
  window.__studio_theme.current = theme;
  window.dispatchEvent(new CustomEvent("studio-theme-change", { detail: { theme } }));
}

function initTheme() {
  // The studio opens in the white/day theme: the owner asked for light interfaces
  // everywhere, so the OS dark-mode setting must not silently override that on
  // first load. Night and glass stay one click away (Alt+2 / Alt+3).
  const saved = localStorage.getItem(THEME_PREFERENCE_KEY);
  return saved && VALID_THEMES.includes(saved) ? saved : "day";
}

function setupKeyboardShortcuts() {
  const byKey = { 1: "day", 2: "night", 3: "glass" };
  const handleKeyDown = (e) => {
    if (e.altKey && byKey[e.key]) applyTheme(byKey[e.key]);
  };
  window.addEventListener("keydown", handleKeyDown);
  return () => window.removeEventListener("keydown", handleKeyDown);
}

const currentTheme = initTheme();
document.documentElement.setAttribute("data-theme", currentTheme);
setupKeyboardShortcuts();

window.__studio_theme = {
  current: currentTheme,
  set: applyTheme,
};

createRoot(document.getElementById("root")).render(<App />);
