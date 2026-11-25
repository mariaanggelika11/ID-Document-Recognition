"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import type { ApiFailure, OcrResult } from "@/types/ocr";
import { CameraCapture } from "./camera-capture";
import { CropEditor, type CropRect } from "./crop-editor";
import { Icon } from "./icon";
import { ImagePreview } from "./image-preview";
import { ExtractedImages } from "./extracted-images";
import { ResultFields, fieldLabel } from "./result-fields";
import { compactResult, presentAdditionalFields, presentImportantFields, relevantWarnings } from "@/lib/result-presentation";
import { inspectImagePreview, type ImagePreflight } from "@/lib/image-preflight";
import { documentBoundary } from "@/lib/document-region";

const MAX_FILE_BYTES = 10 * 1024 * 1024;
const MIME_TYPES = ["image/jpeg", "image/png", "image/webp"];
interface PreparedFile { file: File }
interface CropSession { source: File; selected: File; url: string; initialRect?: CropRect }

async function readResponse(response: Response): Promise<OcrResult> {
  const body = await response.json();
  if (!response.ok) {
    const failure = body as ApiFailure;
    throw new Error(failure.error?.message || (typeof failure.detail === "string" ? failure.detail : failure.detail?.message) || failure.message || "The document could not be processed. Try another image.");
  }
  return body as OcrResult;
}

export function OcrWorkspace() {
  const input = useRef<HTMLInputElement>(null);
  const pendingController = useRef<AbortController | null>(null);
  const currentFile = useRef<File | null>(null);
  const originalFile = useRef<File | null>(null);
  const lastCropRect = useRef<CropRect | undefined>(undefined);
  const scanStartedAt = useRef(0);
  const generation = useRef(0);
  const preparedFile = useRef<PreparedFile | null>(null);
  const capabilitiesRequest = useRef<AbortController | null>(null);
  const requestSequence = useRef(0);
  const capabilitiesSequence = useRef(0);
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [readyFile, setReadyFile] = useState<PreparedFile | null>(null);
  const [diagnosticsAllowed, setDiagnosticsAllowed] = useState(false);
  const [pipelineRevision, setPipelineRevision] = useState("");
  const [requestDiagnostics, setRequestDiagnostics] = useState(false);
  const [includeAdditional, setIncludeAdditional] = useState(false);
  const [camera, setCamera] = useState(false);
  const [cropSession, setCropSession] = useState<CropSession | null>(null);
  const [preflight, setPreflight] = useState<ImagePreflight | null>(null);
  const [scanElapsed, setScanElapsed] = useState(0);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState<"scan" | "review" | "rotate" | null>(null);
  const [result, setResult] = useState<OcrResult | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [activeField, setActiveField] = useState<string | null>(null);
  const [tab, setTab] = useState<"fields" | "image" | "json">("fields");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [editing, setEditing] = useState(false);

  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  useEffect(() => () => { if (cropSession) URL.revokeObjectURL(cropSession.url); }, [cropSession]);
  useEffect(() => () => pendingController.current?.abort(), []);
  useEffect(() => {
    if (busy !== "scan") return;
    const timer = setInterval(() => setScanElapsed(Math.floor((Date.now() - scanStartedAt.current) / 1000)), 1000);
    return () => clearInterval(timer);
  }, [busy]);
  useEffect(() => {
    const refreshCapabilities = () => {
      if (document.visibilityState === "hidden") return;
      capabilitiesRequest.current?.abort();
      const controller = new AbortController();
      const sequence = ++requestSequence.current;
      capabilitiesRequest.current = controller;
      fetch("/api/capabilities", { cache: "no-store", signal: controller.signal }).then(async (response) => {
        if (!response.ok) return;
        const capabilities = await response.json();
        if (!controller.signal.aborted && sequence >= capabilitiesSequence.current) {
          capabilitiesSequence.current = sequence;
          setDiagnosticsAllowed(capabilities.diagnostics_enabled === true);
          if (typeof capabilities.pipeline_revision === "string") setPipelineRevision(capabilities.pipeline_revision);
        }
      }).catch(() => {});
    };
    refreshCapabilities();
    window.addEventListener("focus", refreshCapabilities);
    document.addEventListener("visibilitychange", refreshCapabilities);
    return () => {
      capabilitiesRequest.current?.abort();
      window.removeEventListener("focus", refreshCapabilities);
      document.removeEventListener("visibilitychange", refreshCapabilities);
    };
  }, []);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 6000);
    return () => clearTimeout(timer);
  }, [notice]);

  const selectFile = useCallback((selected: File, preserveOriginal = false) => {
    setError(""); setNotice("");
    if (!MIME_TYPES.includes(selected.type)) { setError("This format is not supported. Choose a JPEG, PNG, or WebP image. For HEIC photos, export to JPEG first."); return; }
    if (selected.size > MAX_FILE_BYTES) { setError("This image is too large. Choose a file smaller than 10 MB."); return; }
    if (!selected.size) { setError("This file is empty. Choose another photo of the license front."); return; }
    pendingController.current?.abort(); pendingController.current = null; generation.current += 1;
    if (!preserveOriginal) { originalFile.current = selected; lastCropRect.current = undefined; }
    setCropSession(null); setPreflight(null);
    setIncludeAdditional(false);
    currentFile.current = selected; preparedFile.current = null; setReadyFile(null); setBusy(null);
    setEditing(false); setFile(selected); setUrl(URL.createObjectURL(selected)); setResult(null); setValues({}); setTab("fields"); setActiveField(null);
  }, []);

  const setRecognition = useCallback((recognized: OcrResult) => {
    setResult(recognized);
    setValues({ ...Object.fromEntries(Object.entries(recognized.fields).map(([key, field]) => [key, field.value || ""])), issuing_jurisdiction: recognized.issuing_jurisdiction.code || "" });
  }, []);
  const originalValue = (key: string) => key === "issuing_jurisdiction" ? result?.issuing_jurisdiction.code || "" : result?.fields[key]?.value || "";
  const dirty = !!result && Object.entries(values).some(([key, value]) => value !== originalValue(key));
  const displayedWarnings = result ? relevantWarnings(result, includeAdditional) : [];
  const exportedResult = result ? compactResult(result, includeAdditional) : null;
  const diagnosticsVisible = diagnosticsAllowed && requestDiagnostics && !!result?.diagnostics;
  const resultOutdated = !!result && !!pipelineRevision && result.processing.pipeline_revision !== pipelineRevision;

  const scanFile = useCallback(async (selected: File) => {
    if (currentFile.current !== selected || preparedFile.current?.file !== selected || pendingController.current) return;
    const controller = new AbortController(); pendingController.current = controller;
    const requestGeneration = ++generation.current;
    const recognitionSequence = ++requestSequence.current;
    scanStartedAt.current = Date.now(); setScanElapsed(0);
    setBusy("scan"); setError(""); setNotice(""); setResult(null); setValues({});
    const form = new FormData(); form.append("file", selected);
    if (diagnosticsAllowed && requestDiagnostics) form.append("diagnostics", "true");
    try {
      const response = await fetch("/api/ocr", { method: "POST", body: form, signal: controller.signal });
      const recognized = await readResponse(response);
      if (!controller.signal.aborted && generation.current === requestGeneration && currentFile.current === selected) {
        // Ignore capabilities responses started before this scan; keep a newer
        // server revision observed while an older scan was still running.
        if (recognized.processing.pipeline_revision && recognitionSequence >= capabilitiesSequence.current) {
          capabilitiesSequence.current = recognitionSequence;
          setPipelineRevision(recognized.processing.pipeline_revision);
        }
        setRecognition(recognized); setTab("fields"); setNotice(recognized.requires_review ? "Extraction finished. Review the highlighted fields before using the data." : "Extraction finished. Review the extracted information before export.");
      }
    } catch (reason) { if (!controller.signal.aborted && generation.current === requestGeneration) setError(reason instanceof Error ? reason.message : "A network error interrupted processing. Check your connection and try again."); }
    finally { if (pendingController.current === controller) { setBusy(null); pendingController.current = null; } }
  }, [diagnosticsAllowed, requestDiagnostics, setRecognition]);

  useEffect(() => {
    if (!file || !url) return;
    let active = true;
    const image = new Image(); image.src = url;
    (async () => {
      try {
        await image.decode();
        const feedback = inspectImagePreview(image);
        if (!active || currentFile.current !== file) return;
        const prepared = { file };
        setPreflight(feedback);
        preparedFile.current = prepared; setReadyFile(prepared);
      } catch {
        if (active && currentFile.current === file) setError("This image could not be decoded. Choose a valid JPEG, PNG, or WebP photo.");
      }
    })();
    return () => { active = false; };
  }, [file, url]);

  function scan() { if (file && readyFile && !busy) void scanFile(file); }

  async function review() {
    if (!result || !dirty || busy) return;
    const controller = new AbortController(); pendingController.current = controller;
    setBusy("review"); setError("");
    const corrections = Object.fromEntries(Object.entries(values).filter(([key, value]) => value !== originalValue(key)).map(([key, value]) => [key, value.trim() || null]));
    try {
      const response = await fetch("/api/review", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ result, corrections }), signal: controller.signal });
      const reviewed = await readResponse(response);
      if (!controller.signal.aborted) { setRecognition(reviewed); setNotice("Corrections saved and revalidated. Original OCR evidence is preserved for this session."); }
    } catch (reason) { if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "Corrections could not be saved. Try again."); }
    finally { if (pendingController.current === controller) { setBusy(null); pendingController.current = null; } }
  }

  function cancel() {
    generation.current += 1; pendingController.current?.abort(); pendingController.current = null; setBusy(null);
    setNotice("Request cancelled. You can scan again. Processing already started on the server may finish.");
  }
  function reset() {
    generation.current += 1; pendingController.current?.abort(); pendingController.current = null;
    currentFile.current = null; preparedFile.current = null;
    originalFile.current = null; lastCropRect.current = undefined; setCropSession(null); setPreflight(null);
    setIncludeAdditional(false);
    setReadyFile(null); setFile(null); setUrl(""); setResult(null); setValues({}); setError(""); setNotice(""); setBusy(null); setActiveField(null);
    if (input.current) input.current.value = "";
  }
  function openCrop() {
    const source = originalFile.current || file;
    if (!source || !file || busy) return;
    let initialRect = lastCropRect.current;
    const boundary = documentBoundary(result);
    if (!initialRect && boundary && result) {
      const x = boundary.map(point => point[0] / result.image.width * 100);
      const y = boundary.map(point => point[1] / result.image.height * 100);
      initialRect = { left: Math.max(0, Math.min(...x) - 2.5), top: Math.max(0, Math.min(...y) - 2.5), right: Math.min(100, Math.max(...x) + 2.5), bottom: Math.min(100, Math.max(...y) + 2.5) };
    }
    setCropSession({ source, selected: file, url: URL.createObjectURL(source), initialRect });
  }
  function applyCrop(cropped: File, rect: CropRect) {
    if (!cropSession || currentFile.current !== cropSession.selected || originalFile.current !== cropSession.source) return;
    lastCropRect.current = rect;
    if (cropped === currentFile.current) { setCropSession(null); return; }
    selectFile(cropped, true);
    setNotice("Crop applied. Click Analyze document when ready.");
  }
  async function rotate() {
    if (!file || !url || busy) return;
    setBusy("rotate"); setError("");
    try {
      const image = new Image(); image.src = url;
      await image.decode();
      const canvas = document.createElement("canvas"); canvas.width = image.naturalHeight; canvas.height = image.naturalWidth;
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Image rotation is not available in this browser.");
      context.translate(canvas.width / 2, canvas.height / 2); context.rotate(Math.PI / 2); context.drawImage(image, -image.naturalWidth / 2, -image.naturalHeight / 2);
      const blob = await new Promise<Blob>((resolve, reject) => canvas.toBlob((imageBlob) => imageBlob ? resolve(imageBlob) : reject(new Error("Image rotation failed. Try replacing the image.")), "image/png"));
      selectFile(new File([blob], "rotated-document.png", { type: "image/png" }));
      setNotice("Image rotated. Scan again to extract information from this orientation.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "This image could not be rotated."); }
    finally { setBusy(null); }
  }
  async function copyJson() {
    if (!result || dirty) return;
    try { await navigator.clipboard.writeText(JSON.stringify(exportedResult, null, 2)); setNotice("JSON copied to clipboard. It contains personal information; share it only where authorized."); }
    catch { setError("Clipboard access is unavailable. Use Download JSON or select the text in the JSON tab."); }
  }
  function downloadJson() {
    if (!result || dirty) return;
    const downloadUrl = URL.createObjectURL(new Blob([JSON.stringify(exportedResult, null, 2)], { type: "application/json" }));
    const link = document.createElement("a"); link.href = downloadUrl; link.download = `driver-license-${result.request_id}.json`; link.click();
    setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000);
    setNotice("JSON download started. The downloaded file contains personal information.");
  }

  const important = result ? presentImportantFields(result) : {};
  const additional = result ? presentAdditionalFields(result) : {};
  const displayValue = (key: string) => result?.fields[key]?.value || result?.fields[key]?.raw_value || "";
  return <div className="simple-workspace">
    <header className="simple-header"><Link href="/" className="simple-brand">clearline<span>.</span></Link><span>US driver license · Front side</span></header>
    <main id="workspace" className="simple-main">
      <h1>ID Document Recognition</h1><p className="simple-intro">Upload or take a photo, then click Analyze document.</p>
      {error && <div className="alert page-alert" role="alert"><Icon name="alert"/><span>{error}</span><button className="icon-button" aria-label="Dismiss error" onClick={() => setError("")}><Icon name="close"/></button></div>}
      <div className="simple-grid">
        <section className="simple-input" aria-label="Document input" onDragOver={event => {event.preventDefault(); if (!busy) setDragging(true);}} onDragLeave={() => setDragging(false)} onDrop={event => {event.preventDefault(); setDragging(false); if (!busy && event.dataTransfer.files[0]) selectFile(event.dataTransfer.files[0]);}}>
          <input ref={input} type="file" className="sr-only" aria-label="Upload driver license front" accept="image/jpeg,image/png,image/webp" disabled={!!busy} onChange={event => {if (event.target.files?.[0]) selectFile(event.target.files[0]); event.target.value = "";}}/>
          {file && url ? <div className="simple-selected"><div className="simple-preview">
            {/* Browser-local image, kept in the captured orientation. */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={url} className="source-image" alt="Selected driver license front"/>
          </div><div className="simple-file"><span>{file.name}</span><button className="text-button danger" disabled={!!busy} onClick={reset}>Remove</button></div></div> : <button className={`simple-dropzone ${dragging ? "dragging" : ""}`} onClick={() => input.current?.click()} disabled={!!busy}><Icon name="upload" size={54}/><strong>Drag &amp; drop image</strong><span>JPEG, PNG or WebP · up to 10 MB</span></button>}
          <div className="simple-input-actions"><button className="button secondary" disabled={!!busy} onClick={() => input.current?.click()}><Icon name="upload"/> Upload a photo</button><button className="button secondary" disabled={!!busy} onClick={() => setCamera(true)}><Icon name="camera"/> Take a photo</button></div>
          {file && <div className="simple-tools"><button className="text-button" disabled={!!busy} onClick={openCrop}><Icon name="crop" size={15}/> Adjust crop</button><button className="text-button" disabled={!!busy} onClick={rotate}><Icon name="rotate" size={15}/> Rotate</button></div>}
          <p className="simple-guidance">Keep all four corners visible and the text sharp.</p>
          {preflight && preflight.issues.length > 0 && <details className="simple-quality" aria-label="Photo quality guidance"><summary>Photo tips ({preflight.issues.length})</summary>{preflight.issues.map(issue => <p key={issue.code}>{issue.message}</p>)}</details>}
          {diagnosticsAllowed && <details className="simple-quality"><summary>Developer options</summary><label><input type="checkbox" checked={requestDiagnostics} onChange={event => setRequestDiagnostics(event.target.checked)} disabled={!!busy}/> Include development diagnostics</label></details>}
          <div className="simple-analyze">{busy === "scan" ? <><button className="button primary" disabled><span className="spinner"/> Analyzing…{scanElapsed > 0 && ` ${scanElapsed}s`}</button><button className="text-button" onClick={cancel}>Cancel request</button></> : <button className="button primary" onClick={scan} disabled={!file || !readyFile || !!busy}>Analyze document <Icon name="arrow" size={18}/></button>}</div>
        </section>
        <section className="simple-result" aria-labelledby="results-title" aria-busy={busy === "scan"}>
          <h2 id="results-title">Result</h2>
          <div className="simple-tabs" role="tablist" aria-label="Result format">{([{id:"fields",label:"Extracted text",icon:"file"},{id:"image",label:"Extracted image",icon:"image"},{id:"json",label:"JSON",icon:"code"}] as const).map(item => <button key={item.id} role="tab" aria-selected={tab === item.id} onClick={() => setTab(item.id)}><Icon name={item.icon} size={18}/>{item.label}</button>)}</div>
          {!result ? <div className="simple-empty" role="status">{busy === "scan" ? <><span className="spinner"/><p>Reading your document…</p></> : <p>No extracted data available.</p>}</div> : <div className="simple-result-content">
            {resultOutdated && <div className="result-update" role="status"><Icon name="info" size={18}/><span>Recognition has been updated. Click <strong>Analyze document</strong> to refresh this result.</span></div>}
            {tab === "fields" && <>
              <div className="simple-result-heading"><div><strong>{result.issuing_jurisdiction.name || "Driver license"}</strong><span>{Object.keys(important).length} details read</span></div><button className="text-button" onClick={() => setEditing(!editing)} disabled={!!busy}>{editing ? "Done editing" : "Edit details"}</button></div>
              {displayedWarnings.length > 0 && <details className="simple-warnings"><summary>Review recommended · {displayedWarnings.length} notices</summary><ul>{displayedWarnings.map((warning,index) => <li key={index}>{warning.message}</li>)}</ul></details>}
              {editing ? <ResultFields result={result} values={values} disabled={!!busy} onChange={(key,value) => setValues(current => ({...current,[key]:value}))} onFocus={setActiveField} includeAdditional={includeAdditional} onIncludeAdditionalChange={setIncludeAdditional}/> : <>
                <dl className="simple-data">{Object.keys(important).map(key => <div key={key}><dt>{fieldLabel(key)}</dt><dd>{displayValue(key)}{result.fields[key].status === "needs_review" && <small>Review</small>}</dd></div>)}</dl>
                {Object.keys(additional).length > 0 && <details className="simple-additional"><summary>Additional read details ({Object.keys(additional).length})</summary><dl className="simple-data">{Object.keys(additional).map(key => <div key={key}><dt>{fieldLabel(key)}</dt><dd>{displayValue(key)}</dd></div>)}</dl><label><input type="checkbox" checked={includeAdditional} onChange={event => setIncludeAdditional(event.target.checked)}/> Include these details in JSON</label></details>}
              </>}
            </>}
            {tab === "image" && <><ExtractedImages images={result.extracted_images}/>{url && <details className="extracted-text-regions"><summary>Text regions</summary><div className="output-image"><ImagePreview url={url} result={result} activeField={activeField} inspectUnmatched onInspectEvidence={() => setActiveField(null)} disabled={!!busy} onRotate={rotate} onRemove={reset} onReplace={() => input.current?.click()} onRetake={() => setCamera(true)} onCrop={openCrop}/></div></details>}</>}
            {tab === "json" && <pre className="json-view" aria-label="Structured recognition result">{JSON.stringify(exportedResult,null,2)}</pre>}
            {dirty && <div className="correction-bar"><span>Unsaved corrections</span><button className="button primary small" onClick={review} disabled={!!busy}>{busy === "review" ? "Saving…" : "Save corrections"}</button></div>}
            <div className="simple-exports"><button className="button secondary" onClick={copyJson} disabled={dirty || !!busy}><Icon name="copy" size={16}/> Copy JSON</button><button className="button secondary" onClick={downloadJson} disabled={dirty || !!busy}><Icon name="download" size={16}/> Download JSON</button></div>
            {diagnosticsVisible && <details className="simple-quality"><summary>Development OCR diagnostics</summary><pre className="json-view">{JSON.stringify(result.diagnostics,null,2)}</pre></details>}
          </div>}
        </section>
      </div>
      <footer className="simple-footer">Images stay in this session. Review extracted details before use.</footer>
    </main>
    {camera && <CameraCapture onClose={() => setCamera(false)} onCapture={captured => {selectFile(captured); setCamera(false); setNotice("Photo captured. Click Analyze document when ready.");}}/>}
    {cropSession && <CropEditor key={cropSession.url} file={cropSession.source} url={cropSession.url} initialRect={cropSession.initialRect} onApply={applyCrop} onClose={() => setCropSession(null)}/>}
    <div className={`toast ${notice ? "visible" : ""}`} role="status" aria-live="polite">{notice && <><Icon name="check" size={18}/><span>{notice}</span><button className="icon-button" aria-label="Dismiss notification" onClick={() => setNotice("")}><Icon name="close" size={16}/></button></>}</div>
  </div>;
}
