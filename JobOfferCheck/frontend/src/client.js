const api =
  import.meta.env.VITE_API_BASE_URL ??
  (window.location.port === "5173" ? "http://127.0.0.1:8000" : "");
export function key() {
  try {
    let id = localStorage.getItem("offer-device");
    if (!id) {
      id = Array.from(crypto.getRandomValues(new Uint8Array(32)), (b) =>
        b.toString(16).padStart(2, "0"),
      ).join("");
      localStorage.setItem("offer-device", id);
    }
    return { "X-Device-Key": id };
  } catch {
    throw new Error(
      "Browser storage is blocked. Allow site storage to use history, or turn off saving to check this offer.",
    );
  }
}
export async function request(path, options = {}) {
  let res;
  const timeout = AbortSignal.timeout?.(90000);
  try {
    res = await fetch(api + "/api/" + path, { signal: timeout, ...options });
  } catch (error) {
    if (error.name === "TimeoutError")
      throw new Error(
        "This request timed out. Check your connection before trying again.",
      );
    throw new Error(
      "Cannot reach Job Offer Check. Check your connection and try again.",
    );
  }
  const data = await res.json().catch(() => {
    throw new Error("The app couldn’t read the response. Try again.");
  });
  if (!res.ok)
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : "Check the submitted fields and try again.",
    );
  return data;
}
