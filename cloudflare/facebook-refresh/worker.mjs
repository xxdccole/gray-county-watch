const chicagoHour = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/Chicago",
  hour: "numeric",
  hourCycle: "h23",
});

const dispatch = "https://api.github.com/repos/xxdccole/gray-county-watch/actions/workflows/facebook-refresh.yml/dispatches";

async function reportDispatchFailure(pingUrl) {
  const url = new URL(pingUrl);
  if (url.origin !== "https://hc-ping.com" || url.search || url.hash) {
    throw new Error("Invalid Healthchecks endpoint");
  }
  url.pathname = url.pathname.replace(/\/$/, "") + "/fail";
  const response = await fetch(url, {
    method: "POST",
    body: "Cloudflare could not dispatch the Gray County Watch Facebook refresh.",
    redirect: "error",
    signal: AbortSignal.timeout(10000),
  });
  if (!response.ok || (await response.text()).trim() !== "OK") {
    throw new Error("Healthchecks rejected the failure signal");
  }
}

export default {
  async scheduled(event, env) {
    const hour = chicagoHour.format(new Date(event.scheduledTime));
    if (hour !== "08" && hour !== "8" && hour !== "20") return;

    try {
      if (!env.GITHUB_DISPATCH_TOKEN) throw new Error("Missing GitHub dispatch token");
      const response = await fetch(dispatch, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.GITHUB_DISPATCH_TOKEN}`,
          Accept: "application/vnd.github+json",
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ ref: "main" }),
        redirect: "error",
        signal: AbortSignal.timeout(15000),
      });
      if (!response.ok) throw new Error(`GitHub dispatch returned HTTP ${response.status}`);
    } catch (error) {
      console.error(error.name === "Error" ? error.message : "GitHub dispatch failed");
      try {
        await reportDispatchFailure(env.HEALTHCHECK_URL);
      } catch {
        console.error("Could not send the Healthchecks failure signal");
      }
      throw new Error("Facebook refresh dispatch failed");
    }
  },
};
