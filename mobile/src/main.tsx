import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Capacitor } from "@capacitor/core";
import { OcrWorkspace } from "@/components/ocr-workspace";
import { configureApiClient } from "@/lib/api-client";
import { createNativePlatform } from "./native-platform";
import { nativeApiFetch } from "./native-http";
import "@/app/globals.css";
import "./mobile.css";

const defaultServer =
  import.meta.env.VITE_CLEARLINE_SERVER_URL || "https://scandriverlicense.bulmar.tech";
const storageKey = "clearline.server-url";

function configure(server: string): string {
  const value = server.trim();
  if (new URL(value).protocol !== "https:")
    throw new Error("Use the HTTPS address of your Clearline server.");
  configureApiClient({
    baseUrl: value,
    transport: Capacitor.isNativePlatform() ? nativeApiFetch : undefined,
  });
  return value.replace(/\/+$/, "");
}

function initialServer(): string {
  try {
    return configure(localStorage.getItem(storageKey) || defaultServer);
  } catch {
    return configure(defaultServer);
  }
}

const serverAtStartup = initialServer();
const restoreErrors = new EventTarget();
const native = Capacitor.isNativePlatform()
  ? createNativePlatform((message) =>
      restoreErrors.dispatchEvent(new CustomEvent("error", { detail: message })),
    )
  : null;

function ConnectionDialog({
  server,
  onSave,
  onClose,
}: {
  server: string;
  onSave: (server: string) => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [value, setValue] = useState(server);
  const [error, setError] = useState("");
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      className="connection-dialog"
      aria-labelledby="connection-title"
      onCancel={onClose}
    >
      <h2 id="connection-title">Clearline server</h2>
      <p>Photos are analyzed by this server after you tap Analyze document.</p>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          try {
            const selected = configure(value);
            localStorage.setItem(storageKey, selected);
            onSave(selected);
          } catch (reason) {
            setError(
              reason instanceof Error ? reason.message : "Enter a valid HTTPS server address.",
            );
          }
        }}
      >
        <label htmlFor="server-url">Server address</label>
        <input
          id="server-url"
          type="url"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          required
        />
        <p className="muted">Changing the server clears the current photo and results.</p>
        {error && (
          <p role="alert" className="connection-error">
            {error}
          </p>
        )}
        <div className="dialog-actions">
          <button className="button secondary" type="button" onClick={onClose}>
            Cancel
          </button>
          <button className="button primary" type="submit">
            Use server
          </button>
        </div>
      </form>
    </dialog>
  );
}

function MobileApp() {
  const [server, setServer] = useState(serverAtStartup);
  const [settings, setSettings] = useState(false);
  const [restoreError, setRestoreError] = useState("");
  useEffect(() => {
    const listener = (event: Event) => setRestoreError((event as CustomEvent<string>).detail);
    restoreErrors.addEventListener("error", listener);
    return () => restoreErrors.removeEventListener("error", listener);
  }, []);
  return (
    <>
      <div className="mobile-server-bar">
        <span>{new URL(server).hostname}</span>
        <button type="button" onClick={() => setSettings(true)} aria-label="Change server">
          Server
        </button>
      </div>
      {restoreError && (
        <div className="mobile-message" role="alert">
          {restoreError}
          <button onClick={() => setRestoreError("")} aria-label="Dismiss message">
            ×
          </button>
        </div>
      )}
      <OcrWorkspace key={server} platform={native?.platform} />
      {settings && (
        <ConnectionDialog
          server={server}
          onClose={() => setSettings(false)}
          onSave={(selected) => {
            setServer(selected);
            setSettings(false);
            setRestoreError("");
          }}
        />
      )}
    </>
  );
}

createRoot(document.getElementById("root")!).render(<MobileApp />);
if (import.meta.hot) import.meta.hot.dispose(() => native?.dispose());
