/** Optional native operations. Omitting an operation retains browser behavior. */
export interface WorkspacePlatform {
  takePhoto?: () => Promise<File | null>;
  pickPhoto?: () => Promise<File | null>;
  copyText?: (text: string) => Promise<void>;
  saveFile?: (filename: string, blob: Blob) => Promise<void>;
  subscribeRestoredPhoto?: (listener: (file: File) => void) => () => void;
}
