function canvasBlob(canvas: HTMLCanvasElement) {
  return new Promise<Blob>((resolve, reject) =>
    canvas.toBlob(
      (blob) =>
        blob
          ? resolve(blob)
          : reject(
              new Error("The camera image could not be captured. Try again or upload a photo."),
            ),
      "image/jpeg",
      0.95,
    ),
  );
}

export async function captureCameraPhoto(video: HTMLVideoElement): Promise<File> {
  if (!video.videoWidth || !video.videoHeight)
    throw new Error("The camera is not ready. Wait a moment and try again.");
  // Capture exactly what is visible now. Native still capture can wait for the
  // sensor and return a differently oriented photo from this preview frame.
  const canvas = document.createElement("canvas");
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("Camera capture is unavailable. Upload a photo instead.");
  context.drawImage(video, 0, 0);
  const photo = await canvasBlob(canvas);
  return new File([photo], "camera-capture.jpg", { type: "image/jpeg" });
}
