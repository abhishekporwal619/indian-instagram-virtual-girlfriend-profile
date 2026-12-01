import React, { useCallback, useEffect, useState } from "react";
import { api, management } from "./api.js";

const POINT_ORDER = [
  "create_button",
  "reels_tab",
  "upload_area",
  "caption_box",
  "location_box",
  "audience_dropdown",
  "schedule_toggle",
  "schedule_datetime",
  "share_button",
  "close_dialog",
];

const DESCRIPTIONS = {
  create_button: "Top 'Create' button in Creator Studio",
  reels_tab: "Reels tab in create dialog",
  upload_area: "Drag-drop / browse area for video",
  caption_box: "Caption textarea",
  location_box: "Location input",
  audience_dropdown: "Audience/visibility dropdown",
  schedule_toggle: "Schedule post toggle",
  schedule_datetime: "Date/time picker",
  share_button: "Final Share/Post button",
  close_dialog: "Close dialog X",
};

export default function BrowserCalibration({ notify = () => {} }) {
  const [calibration, setCalibration] = useState({});
  const [edited, setEdited] = useState({});
  const [busy, setBusy] = useState(false);
  const [windowTitle, setWindowTitle] = useState("Instagram");
  const [foundWindow, setFoundWindow] = useState(null);
  const [showEditor, setShowEditor] = useState(false);

  const load = useCallback(async () => {
    try {
      const c = await api.browserCalibration();
      setCalibration(c);
      setEdited({ ...c });
    } catch (e) {
      notify(e.response?.data?.detail || e.message);
    }
  }, [notify]);

  useEffect(() => { load(); }, [load]);

  const handleChange = (name, field, value) => {
    setEdited((prev) => ({
      ...prev,
      [name]: { ...prev[name], [field]: parseFloat(value) },
    }));
  };

  const save = async () => {
    setBusy(true);
    try {
      await api.browserUpdateCalibration(edited);
      setCalibration(edited);
      setShowEditor(false);
      notify("Calibration saved");
    } catch (e) {
      notify(e.response?.data?.detail || e.message);
    } finally {
      setBusy(false);
    }
  };

  const startCalibration = async () => {
    setBusy(true);
    try {
      await api.browserCalibrate(windowTitle);
      await load();
      notify("Interactive calibration complete");
    } catch (e) {
      notify(e.response?.data?.detail || e.message);
    } finally {
      setBusy(false);
    }
  };

  const findWindow = async () => {
    setBusy(true);
    try {
      const w = await api.browserFindWindow(windowTitle);
      setFoundWindow(w);
      notify(`Found: ${w.title} (${w.width}x${w.height})`);
    } catch (e) {
      setFoundWindow(null);
      notify(e.response?.data?.detail || e.message);
    } finally {
      setBusy(false);
    }
  };

  const activateWindow = async () => {
    setBusy(true);
    try {
      await api.browserActivateWindow(windowTitle);
      notify("Window activated");
    } catch (e) {
      notify(e.response?.data?.detail || e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
        <h3 style={{ margin: 0 }}>Browser Automation Calibration</h3>
        <div className="row" style={{ gap: 8 }}>
          {!showEditor && (
            <button className="btn sm secondary" onClick={() => setShowEditor(true)}>
              Edit points
            </button>
          )}
          {showEditor && (
            <button className="btn sm secondary" onClick={() => { setEdited({ ...calibration }); setShowEditor(false); }}>
              Cancel
            </button>
          )}
          {showEditor && (
            <button className="btn sm" disabled={busy} onClick={save}>
              Save
            </button>
          )}
        </div>
      </div>

      <p className="small muted" style={{ marginTop: 4 }}>
        Coordinates are stored as fractions of the browser window's client area (0–1).
        Run <b>Find window</b> first to verify the target, then <b>Interactive calibration</b>
        to click each target in order. Press ESC to stop early.
      </p>

      {/* Window finder */}
      <div className="row" style={{ marginTop: 12, flexWrap: "wrap", gap: 8, alignItems: "center" }}>
        <input
          type="text"
          placeholder="Window title substring (e.g. Instagram)"
          value={windowTitle}
          onChange={(e) => setWindowTitle(e.target.value)}
          style={{ minWidth: 200, flex: 1 }}
        />
        <button className="btn sm" disabled={busy} onClick={findWindow}>Find window</button>
        <button className="btn sm secondary" disabled={busy || !foundWindow} onClick={activateWindow}>Activate</button>
      </div>

      {foundWindow && (
        <div className="row" style={{ marginTop: 8, gap: 8, flexWrap: "wrap" }}>
          <span className="tag green">Found</span>
          <span className="small mono">{foundWindow.title}</span>
          <span className="small muted">at ({foundWindow.left}, {foundWindow.top})</span>
          <span className="small muted">{foundWindow.width}×{foundWindow.height}</span>
        </div>
      )}

      {/* Calibration table */}
      <div style={{ marginTop: 16 }}>
        {showEditor ? (
          <table>
            <thead>
              <tr>
                <th>Point</th>
                <th style={{ textAlign: "right" }}>X</th>
                <th style={{ textAlign: "right" }}>Y</th>
                <th>Description</th>
              </tr>
            </thead>
            <tbody>
              {POINT_ORDER.map((name) => {
                const pt = edited[name] || calibration[name] || { x_frac: 0.5, y_frac: 0.5 };
                return (
                  <tr key={name}>
                    <td className="mono small">{name}</td>
                    <td style={{ textAlign: "right" }}>
                      <input
                        type="number"
                        step="0.001"
                        min="0"
                        max="1"
                        value={pt.x_frac}
                        onChange={(e) => handleChange(name, "x_frac", e.target.value)}
                        style={{ width: 70 }}
                      />
                    </td>
                    <td style={{ textAlign: "right" }}>
                      <input
                        type="number"
                        step="0.001"
                        min="0"
                        max="1"
                        value={pt.y_frac}
                        onChange={(e) => handleChange(name, "y_frac", e.target.value)}
                        style={{ width: 70 }}
                      />
                    </td>
                    <td className="small muted">{DESCRIPTIONS[name]}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Point</th>
                <th style={{ textAlign: "right" }}>X</th>
                <th style={{ textAlign: "right" }}>Y</th>
                <th>Description</th>
              </tr>
            </thead>
            <tbody>
              {POINT_ORDER.map((name) => {
                const pt = calibration[name] || { x_frac: 0.5, y_frac: 0.5 };
                return (
                  <tr key={name}>
                    <td className="mono small">{name}</td>
                    <td style={{ textAlign: "right" }}><span className="mono small">{pt.x_frac.toFixed(4)}</span></td>
                    <td style={{ textAlign: "right" }}><span className="mono small">{pt.y_frac.toFixed(4)}</span></td>
                    <td className="small muted">{DESCRIPTIONS[name]}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* Interactive calibration button */}
      <div style={{ marginTop: 16 }}>
        <button
          className="btn"
          disabled={busy}
          onClick={startCalibration}
          style={{ width: "100%" }}
        >
          {busy ? "Calibrating…" : "Start interactive calibration"}
        </button>
        <p className="small muted" style={{ marginTop: 8 }}>
          Opens a blocking session on the backend — click each target in the browser window.
          The backend must have access to the display (not headless).
        </p>
      </div>
    </div>
  );
}