import { cpSync, existsSync, mkdirSync, readdirSync } from "node:fs";
import { spawn } from "node:child_process";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const mobile = join(root, "mobile");
const action = process.argv[2] || "run";
if (!["run", "apk", "open", "sync"].includes(action)) {
  console.error("Use npm run android, android:apk, android:open, or android:sync.");
  process.exit(1);
}
const npm = process.platform === "win32" ? "npm.cmd" : "npm";
const sdk = [
  process.env.ANDROID_HOME,
  process.env.ANDROID_SDK_ROOT,
  join(homedir(), "Library/Android/sdk"),
  join(homedir(), "Android/Sdk"),
  process.env.LOCALAPPDATA && join(process.env.LOCALAPPDATA, "Android/Sdk"),
].find((path) => path && existsSync(join(path, "platform-tools")));

function installedJdk21() {
  const directory = join(homedir(), "Library/Java/JavaVirtualMachines");
  if (!existsSync(directory)) return undefined;
  return readdirSync(directory)
    .filter((name) => /(?:21[.-]|-21\.)/.test(name))
    .map((name) => join(directory, name, "Contents/Home"))
    .find((path) => existsSync(join(path, "bin/java")));
}
const java =
  process.env.JAVA_HOME ||
  installedJdk21() ||
  (existsSync("/Applications/Android Studio.app/Contents/jbr/Contents/Home")
    ? "/Applications/Android Studio.app/Contents/jbr/Contents/Home"
    : undefined);
const environment = {
  ...process.env,
  ...(sdk ? { ANDROID_HOME: sdk, ANDROID_SDK_ROOT: sdk } : {}),
  ...(java ? { JAVA_HOME: java } : {}),
};
let child;
let stopping = false;
for (const signal of ["SIGINT", "SIGTERM"])
  process.on(signal, () => {
    stopping = true;
    child?.kill(signal);
  });

function run(command, args, cwd = mobile) {
  return new Promise((resolveRun, reject) => {
    if (stopping) return reject(new Error("Android build cancelled."));
    child = spawn(command, args, { cwd, env: environment, stdio: "inherit" });
    child.once("error", reject);
    child.once("exit", (code, signal) => {
      child = undefined;
      if (code === 0) resolveRun();
      else
        reject(
          new Error(signal ? "Android build cancelled." : `Command failed with exit code ${code}.`),
        );
    });
  });
}

try {
  if (!existsSync(join(mobile, "node_modules/@capacitor/cli")))
    await run(npm, ["ci", "--no-fund", "--no-audit"]);
  await run(npm, ["run", "sync"]);
  if (action === "sync") {
    console.log("Android project synchronized: mobile/android");
  } else if (action === "open") {
    await run(join(mobile, "node_modules/.bin/cap"), ["open", "android"]);
  } else {
    if (!sdk)
      throw new Error(
        "Android SDK not found. Install Android Studio and SDK 36, then set ANDROID_HOME.",
      );
    if (!java) throw new Error("JDK 21 not found. Install JDK 21 and set JAVA_HOME.");
    if (action === "run") {
      await run(join(mobile, "node_modules/.bin/cap"), ["run", "android", "--no-sync"]);
    } else {
      const gradle = process.platform === "win32" ? "gradlew.bat" : "./gradlew";
      await run(gradle, [":app:assembleDebug", "--console=plain"], join(mobile, "android"));
      const output = resolve(root, "artifacts/android/Clearline-debug.apk");
      mkdirSync(dirname(output), { recursive: true });
      cpSync(join(mobile, "android/app/build/outputs/apk/debug/app-debug.apk"), output);
      console.log(`\nAPK pengujian siap: ${output}`);
    }
  }
} catch (error) {
  console.error(error instanceof Error ? error.message : "Android build failed.");
  process.exitCode = 1;
}
