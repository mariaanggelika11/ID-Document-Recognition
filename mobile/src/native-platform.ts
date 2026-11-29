import { App } from "@capacitor/app";
import {
  Camera,
  CameraDirection,
  CameraErrorCode,
  CameraResultType,
  CameraSource,
  type Photo,
} from "@capacitor/camera";
import { Capacitor } from "@capacitor/core";
import { Clipboard } from "@capacitor/clipboard";
import { Directory, Filesystem } from "@capacitor/filesystem";
import { Share } from "@capacitor/share";
import type { WorkspacePlatform } from "@/lib/workspace-platform";

const cancellationCodes = new Set<string>([
  CameraErrorCode.TakePhotoCancelled,
  CameraErrorCode.ChooseMediaCancelled,
  CameraErrorCode.EditPhotoCancelled,
]);

function cancelled(error: unknown): boolean {
  return (
    !!error &&
    typeof error === "object" &&
    (("code" in error && cancellationCodes.has(String(error.code))) ||
      ("message" in error && /^User cancel(?:led|ed)/i.test(String(error.message))))
  );
}

async function removeOwnedCapture(uri?: string): Promise<void> {
  if (!uri) return;
  // Never delete a user's gallery source. Only temporary files owned by this app.
  const path = uri.replace(/^file:\/\//, "");
  const internalCache = /^\/data\/(?:user\/\d+|data)\/tech\.bulmar\.clearline\/cache\//.test(path);
  const cameraFile =
    /^\/storage\/emulated\/\d+\/Android\/data\/tech\.bulmar\.clearline\/files\/Pictures\/JPEG_\d{8}_\d{6}_[^/]+\.jpg$/.test(
      path,
    );
  if (!internalCache && !cameraFile) return;
  await Filesystem.deleteFile({ path: uri }).catch(() => {});
}

async function clearCameraFiles(): Promise<void> {
  // getPhoto can leave its original temporary file behind after cancellation.
  // This is the app's private external-files Pictures directory, not the gallery.
  const entries = await Filesystem.readdir({
    path: "Pictures",
    directory: Directory.External,
  }).catch(() => null);
  for (const file of entries?.files || []) {
    if (file.type === "file" && /^JPEG_\d{8}_\d{6}_[^/]+\.jpg$/.test(file.name)) {
      await Filesystem.deleteFile({
        path: `Pictures/${file.name}`,
        directory: Directory.External,
      }).catch(() => {});
    }
  }
}

async function photoFile(photo: Photo, source: "camera" | "gallery"): Promise<File> {
  const path = photo.webPath || (photo.path && Capacitor.convertFileSrc(photo.path));
  if (!path) throw new Error("The photo could not be opened. Please take it again.");
  try {
    const response = await fetch(path);
    if (!response.ok) throw new Error("The photo could not be read. Please choose another image.");
    const blob = await response.blob();
    const format = photo.format?.toLowerCase();
    const mime = blob.type.startsWith("image/")
      ? blob.type
      : format === "png"
        ? "image/png"
        : format === "webp"
          ? "image/webp"
          : "image/jpeg";
    const extension = mime === "image/png" ? "png" : mime === "image/webp" ? "webp" : "jpg";
    return new File([blob], `${source}-photo.${extension}`, { type: mime });
  } finally {
    // Read into memory first, then remove only app-owned temporary copies.
    await removeOwnedCapture(photo.path);
    if (source === "camera") await clearCameraFiles();
  }
}

function blobBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1]);
    reader.onerror = () => reject(new Error("The file could not be prepared for export."));
    reader.readAsDataURL(blob);
  });
}

async function pruneExports(): Promise<void> {
  const entries = await Filesystem.readdir({ path: "exports", directory: Directory.Cache }).catch(
    () => null,
  );
  for (const file of entries?.files || []) {
    if (file.type === "file" && file.mtime < Date.now() - 24 * 60 * 60 * 1000) {
      await Filesystem.deleteFile({
        path: `exports/${file.name}`,
        directory: Directory.Cache,
      }).catch(() => {});
    }
  }
}

export function createNativePlatform(onRestoreError: (message: string) => void): {
  platform: WorkspacePlatform;
  dispose: () => void;
} {
  const listeners = new Set<(photo: File) => void>();
  let queuedPhoto: File | null = null;
  let disposed = false;
  const restored = App.addListener("appRestoredResult", (event) => {
    if (event.pluginId !== "Camera" || !event.success || event.methodName !== "getPhoto") return;
    const source = "camera";
    const photo = event.data;
    if (!photo) return;
    void photoFile(photo, source)
      .then((file) => {
        if (disposed) return;
        if (!listeners.size) queuedPhoto = file;
        else listeners.forEach((listener) => listener(file));
      })
      .catch(() => onRestoreError("The camera was interrupted. Please take the photo again."));
  });
  const back = App.addListener("backButton", () => {
    const dialog = document.querySelector<HTMLDialogElement>("dialog[open]");
    if (dialog) dialog.dispatchEvent(new Event("cancel", { cancelable: true }));
    else void App.minimizeApp();
  });
  void pruneExports();

  return {
    platform: {
      async takePhoto() {
        try {
          // Camera 8.2.7's getPhoto path persists the pending camera call;
          // its newer takePhoto path currently loses it after Android kills
          // the app while the external camera Activity is open.
          const photo = await Camera.getPhoto({
            source: CameraSource.Camera,
            resultType: CameraResultType.Uri,
            quality: 100,
            correctOrientation: true,
            saveToGallery: false,
            direction: CameraDirection.Rear,
            allowEditing: false,
          });
          return await photoFile(photo, "camera");
        } catch (error) {
          if (cancelled(error)) return null;
          throw new Error(
            "The camera could not take a photo. Check camera access or choose a photo instead.",
          );
        } finally {
          await clearCameraFiles();
        }
      },
      async pickPhoto() {
        try {
          const photo = await Camera.getPhoto({
            source: CameraSource.Photos,
            resultType: CameraResultType.Uri,
            quality: 100,
            correctOrientation: true,
            allowEditing: false,
            saveToGallery: false,
          });
          return await photoFile(photo, "gallery");
        } catch (error) {
          if (cancelled(error)) return null;
          throw new Error("The photo could not be opened. Choose a JPEG, PNG, or WebP image.");
        }
      },
      async copyText(text) {
        await Clipboard.write({ string: text, label: "Clearline document details" });
      },
      async saveFile(filename, blob) {
        const path = `exports/${crypto.randomUUID()}-${filename.replace(/[^a-zA-Z0-9._-]/g, "_")}`;
        const saved = await Filesystem.writeFile({
          path,
          directory: Directory.Cache,
          data: await blobBase64(blob),
          recursive: true,
        });
        try {
          await Share.share({
            files: [saved.uri],
            title: "Clearline document",
            dialogTitle: "Save or share this file",
          });
        } catch (error) {
          if (error instanceof Error && error.message === "Share canceled") return;
          throw error;
        }
      },
      subscribeRestoredPhoto(listener) {
        listeners.add(listener);
        if (queuedPhoto) {
          const photo = queuedPhoto;
          queuedPhoto = null;
          queueMicrotask(() => {
            if (listeners.has(listener)) listener(photo);
          });
        }
        return () => {
          listeners.delete(listener);
        };
      },
    },
    dispose() {
      disposed = true;
      listeners.clear();
      queuedPhoto = null;
      void restored.then((handle) => handle.remove());
      void back.then((handle) => handle.remove());
    },
  };
}
