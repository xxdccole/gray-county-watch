const chicagoHour = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/Chicago",
  hour: "numeric",
  hourCycle: "h23",
});

const workflows = {
  6: { file: "county-meetings.yml", check: "COUNTY_HEALTHCHECK_URL", label: "county meeting scraper" },
  8: { file: "facebook-refresh.yml", check: "HEALTHCHECK_URL", label: "Facebook refresh" },
  20: { file: "facebook-refresh.yml", check: "HEALTHCHECK_URL", label: "Facebook refresh" },
};

async function reportDispatchFailure(pingUrl, label) {
  const url = new URL(pingUrl);
  if (url.origin !== "https://hc-ping.com" || url.search || url.hash) {
    throw new Error("Invalid Healthchecks endpoint");
  }
  url.pathname = url.pathname.replace(/\/$/, "") + "/fail";
  const response = await fetch(url, {
    method: "POST",
    body: `Cloudflare could not dispatch the Gray County Watch ${label}.`,
    redirect: "error",
    signal: AbortSignal.timeout(10000),
  });
  if (!response.ok || (await response.text()).trim() !== "OK") {
    throw new Error("Healthchecks rejected the failure signal");
  }
}

export default {
  async scheduled(event, env) {
    const hour = Number(chicagoHour.format(new Date(event.scheduledTime)));
    const minute = new Date(event.scheduledTime).getUTCMinutes();
    const job = minute === 30 && hour === 6
      ? { file: "budget-monitor.yml", check: "BUDGET_HEALTHCHECK_URL", label: "budget monitor" }
      : minute === 0 ? workflows[hour] : undefined;
    if (!job) return;

    try {
      if (!env.GITHUB_DISPATCH_TOKEN) throw new Error("Missing GitHub dispatch token");
      const dispatch = `https://api.github.com/repos/xxdccole/gray-county-watch/actions/workflows/${job.file}/dispatches`;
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
        await reportDispatchFailure(env[job.check], job.label);
      } catch {
        console.error("Could not send the Healthchecks failure signal");
      }
      throw new Error(`Gray County Watch ${job.label} dispatch failed`);
    }
  },
};
