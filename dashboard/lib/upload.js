export const ACCEPT = [".mp4", ".mov", ".txt"];
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

async function sha256(file) {
  // shortcut: reads the whole file into memory (fine up to the 1 GB limit); hash in pieces if the limit grows
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

export async function json(res) {
  const body = await res.json().catch(() => ({}));
  return { ok: res.ok, status: res.status, ...body };
}

// Sends the file in chunks. The server says where it is, so a dropped connection or a reload resumes.
export async function upload(file, progress) {
  if (!ACCEPT.some((x) => file.name.toLowerCase().endsWith(x))) throw new Error("Only .mp4, .mov and .txt files are accepted.");
  progress("Checking the file…", 0);
  const start = await json(await fetch("/api/uploads", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: file.name, size: file.size, sha256: await sha256(file) }),
  }));
  if (!start.ok) throw new Error(start.error || "The upload was refused.");
  let offset = start.offset, failures = 0;
  for (;;) {
    progress("Uploading", Math.floor((offset / file.size) * 100));
    let res;
    try {
      res = await json(await fetch(`/api/uploads/${start.id}?offset=${offset}`, { method: "PUT", body: file.slice(offset, offset + start.chunk) }));
    } catch {
      res = { ok: false, status: 0 };
    }
    if (res.ok) {
      failures = 0;
      offset = res.offset;
      if (res.status === "receiving") continue;
      return start.id;
    }
    if (res.status === 409 && Number.isInteger(res.offset)) { offset = res.offset; continue; }
    if (res.status && res.status < 500) throw new Error(res.error || "The upload was refused.");
    if (++failures > 30) throw new Error("The connection keeps failing. Drop the same file again to resume.");
    progress("Connection lost, retrying", Math.floor((offset / file.size) * 100));
    await wait(Math.min(1000 * failures, 10000));
  }
}

