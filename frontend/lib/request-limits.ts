// The service has a 10s processing budget. Allow transport/body decoding a
// little extra time, while keeping a broken connection from trapping the UI.
export const RECOGNITION_REQUEST_TIMEOUT_MS = 15_000;
export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
export const UPLOAD_MIME_TYPES: readonly string[] = ["image/jpeg", "image/png", "image/webp"];
