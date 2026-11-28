"use client";

import { useEffect, useRef, useState } from "react";
import { Icon } from "./icon";
import { captureCameraPhoto } from "@/lib/camera";

export function CameraCapture({
  onCapture,
  onClose,
}: {
  onCapture: (file: File) => void;
  onClose: () => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const mounted = useRef(false);
  const capturePending = useRef(false);
  const [ready, setReady] = useState(false);
  const [capturing, setCapturing] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    dialog.current?.showModal();
    mounted.current = true;
    let active = true;
    let stream: MediaStream | undefined;
    if (!navigator.mediaDevices?.getUserMedia) {
      queueMicrotask(() => {
        if (active)
          setError(
            "Camera capture needs HTTPS or localhost and a compatible browser. You can upload a photo instead.",
          );
      });
      return;
    }
    navigator.mediaDevices
      .getUserMedia({
        video: {
          facingMode: { ideal: "environment" },
          width: { ideal: 1920 },
          height: { ideal: 1080 },
        },
        audio: false,
      })
      .then(async (media) => {
        stream = media;
        if (!active) {
          media.getTracks().forEach((track) => track.stop());
          return;
        }
        if (video.current) {
          video.current.srcObject = media;
          await video.current.play();
        }
      })
      .catch((reason) => {
        if (!active) return;
        setError(
          reason?.name === "NotAllowedError"
            ? "Camera access was denied. Allow camera access in your browser settings, or upload a photo instead."
            : "The camera could not be opened. Check that another app is not using it, or upload a photo instead.",
        );
      });
    return () => {
      active = false;
      mounted.current = false;
      stream?.getTracks().forEach((track) => track.stop());
    };
  }, []);

  async function capture() {
    const source = video.current;
    if (!source?.videoWidth || capturePending.current) return;
    capturePending.current = true;
    setCapturing(true);
    try {
      const photo = await captureCameraPhoto(source);
      if (mounted.current) onCapture(photo);
    } catch (reason) {
      if (mounted.current)
        setError(
          reason instanceof Error
            ? reason.message
            : "The camera image could not be captured. Try again or upload a photo.",
        );
    } finally {
      capturePending.current = false;
      if (mounted.current) setCapturing(false);
    }
  }

  return (
    <dialog
      ref={dialog}
      className="camera-dialog"
      aria-labelledby="camera-title"
      onCancel={onClose}
    >
      <div className="dialog-heading">
        <div>
          <span className="eyebrow">FRONT SIDE ONLY</span>
          <h2 id="camera-title">Capture your driver license</h2>
        </div>
        <button className="icon-button" onClick={onClose} aria-label="Close camera">
          <Icon name="close" />
        </button>
      </div>
      <p>Place the entire card inside the guide. Use even lighting and avoid reflections.</p>
      {error ? (
        <div className="alert" role="alert">
          <Icon name="alert" />
          <span>{error}</span>
        </div>
      ) : (
        <div className="camera-view">
          <video
            ref={video}
            autoPlay
            playsInline
            muted
            onLoadedData={() => setReady(true)}
            aria-label="Live camera preview"
          />
          <div className="camera-guide" aria-hidden="true">
            <span>DRIVER LICENSE · FRONT</span>
          </div>
          {!ready && (
            <div className="camera-loading" role="status">
              Requesting camera access…
            </div>
          )}
        </div>
      )}
      <div className="dialog-actions">
        <button className="button secondary" onClick={onClose}>
          Use upload instead
        </button>
        <button
          className="button primary"
          onClick={capture}
          disabled={!ready || !!error || capturing}
        >
          <Icon name="camera" /> {capturing ? "Capturing photo…" : "Capture photo"}
        </button>
      </div>
    </dialog>
  );
}
