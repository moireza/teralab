// Product analytics for the official site. All requests require opt-in.
(() => {
  "use strict";
  const tag = document.currentScript;
  const panel = document.querySelector(".analytics-consent");
  const settings = document.querySelector("[data-analytics-settings]");
  if (!tag || !panel || !settings) return;
  const project = tag.dataset.project;
  const canonical = document.querySelector('link[rel="canonical"]').href;
  const primary = "https://teralab.no";
  const blocked = () => navigator.globalPrivacyControl === true || navigator.doNotTrack === "1";
  if (location.origin !== primary || new URL(canonical).origin !== primary || !/^phc_[a-zA-Z0-9]+$/.test(project) || blocked()) {
    settings.hidden = true;
    return;
  }
  const region = tag.dataset.region;
  if (region !== "eu" && region !== "us") return;
  // The EU project goes through PostHog's managed reverse proxy on our own domain, so blockers drop fewer events.
  const endpoint = region === "eu" ? "https://e.teralab.no/i/v0/e/" : "https://" + region + ".i.posthog.com/i/v0/e/";
  const preference = "teralab.usage.v1";
  const session = "teralab.visit.v1";
  let reported = false;
  let lastTrigger = null;

  function choice() {
    try { return localStorage.getItem(preference); } catch { return null; }
  }

  function referral() {
    let host;
    try { host = new URL(document.referrer).hostname.toLowerCase(); } catch { return "direct"; }
    if (host === "teralab.no" || host === "www.teralab.no") return "internal";
    if (/^(www\.)?google\.(com|no|[a-z]{2}|co\.[a-z]{2}|com\.[a-z]{2})$/.test(host)) return "Google";
    for (const [domain, name] of [["bing.com","Bing"],["duckduckgo.com","DuckDuckGo"],["chatgpt.com","ChatGPT"],["perplexity.ai","Perplexity"],["claude.ai","Claude"],["github.com","GitHub"],["linkedin.com","LinkedIn"],["gemini.google.com","Gemini"],["copilot.microsoft.com","Copilot"]]) {
      if (host === domain || host.endsWith("." + domain)) return name;
    }
    return "other";
  }

  function capture(event, details = {}) {
    if (choice() !== "yes" || blocked()) return;
    try {
      let id = sessionStorage.getItem(session);
      if (!id) {
        id = crypto.randomUUID();
        sessionStorage.setItem(session, id);
      }
      const properties = {
        $process_person_profile: false, $geoip_disable: true, $current_url: canonical,
        $pathname: new URL(canonical).pathname, referral_source: referral(), ...details
      };
      const body = JSON.stringify({api_key: project, event, distinct_id: id, properties});
      fetch(endpoint, {method: "POST", mode: "cors", credentials: "omit", referrerPolicy: "no-referrer",
        keepalive: true, headers: {"Content-Type": "application/json"}, body}).catch(() => {});
    } catch { /* A blocked store or tracker must never interfere with the page. */ }
  }

  function pageview() {
    if (choice() === "yes" && !reported) {
      reported = true;
      capture("$pageview");
    }
  }
  panel.hidden = choice() !== null;
  settings.addEventListener("click", () => {
    lastTrigger = settings;
    panel.hidden = false;
    panel.querySelector("button").focus();
  });
  for (const button of panel.querySelectorAll("button")) {
    button.addEventListener("click", () => {
      const allow = button.dataset.analyticsChoice === "yes";
      try {
        localStorage.setItem(preference, allow ? "yes" : "no");
        if (!allow) sessionStorage.removeItem(session);
      } catch { /* Do not send events if the browser cannot retain a choice. */ }
      if (allow) pageview();
      else reported = false;
      panel.hidden = true;
      if (lastTrigger) lastTrigger.focus();
    });
  }
  window.addEventListener("storage", event => {
    if (event.key !== preference) return;
    panel.hidden = choice() !== null;
    if (choice() === "yes") pageview();
    else {
      reported = false;
      try { sessionStorage.removeItem(session); } catch { /* Storage is optional. */ }
    }
  });
  document.addEventListener("click", event => {
    const link = event.target.closest?.("a[href]");
    if (!link) return;
    // A news card opens LinkedIn in a new tab. Count which posts send readers there, and whether to the post or the page.
    if (link.dataset?.linkedinClick !== undefined) {
      capture("linkedin_click", {slug: link.dataset.slug, target: link.dataset.target});
      return;
    }
    const url = new URL(link.href, location.href);
    if (url.origin !== primary) return;
    if (url.pathname === "/forecasts/" && link.classList.contains("flight-cta")) capture("forecast_comparison_opened");
    const file = /\.(xlsx|csv\.gz|csv|json|zip|bundle)$/.exec(url.pathname);
    if (file && (url.pathname.startsWith("/downloads/") || url.pathname.startsWith("/data/")))
      capture("data_download_clicked", {file_type: file[1]});
  });
  document.addEventListener("teralab:liked", event => capture("note_liked", {slug: String(event.detail).slice(0, 80)}));
  document.addEventListener("teralab:calculated", event => {
    if (["household","company","trader"].includes(event.detail)) capture("calculator_used", {tool: event.detail});
  });
  pageview();
})();
