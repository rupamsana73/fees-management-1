(() => {
    const root = document.documentElement;
    const modes = ["system", "light", "dark"];
    const readPreference = () => {
        try {
            const saved = window.localStorage.getItem("feeflow-theme");
            return modes.includes(saved) ? saved : "system";
        } catch (error) {
            console.warn("FeeFlow could not read the saved theme preference.", error);
            return "system";
        }
    };
    const syncThemeButtons = (mode) => {
        document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
            const label = button.querySelector(".theme-toggle-label");
            const name = mode[0].toUpperCase() + mode.slice(1);
            if (label) label.textContent = name;
            button.title = `Theme: ${mode}`;
            button.setAttribute("aria-label", `Change color theme. Current theme: ${mode}`);
            const icon = button.querySelector("i, .theme-toggle-icon");
            if (icon) {
                if (icon.tagName.toLowerCase() === "i") {
                    icon.className = mode === "dark" ? "bi bi-moon-stars" : mode === "light" ? "bi bi-sun" : "bi bi-circle-half";
                } else {
                    icon.textContent = mode === "dark" ? "☾" : mode === "light" ? "☀" : "◐";
                }
            }
        });
    };
    const refreshCharts = () => {
        if (!window.Chart) return;
        const style = getComputedStyle(root);
        const color = style.getPropertyValue("--ink").trim() || "#172033";
        const line = style.getPropertyValue("--line").trim() || "#e6e9f1";
        window.Chart.defaults.color = color;
        window.Chart.defaults.borderColor = line;
        Object.values(window.Chart.instances || {}).forEach((chart) => {
            chart.options.color = color;
            if (chart.options.plugins?.legend?.labels) chart.options.plugins.legend.labels.color = color;
            Object.values(chart.options.scales || {}).forEach((scale) => {
                if (scale.ticks) scale.ticks.color = color;
                if (scale.grid) scale.grid.color = line;
            });
            chart.update("none");
        });
    };
    const applyTheme = (mode) => {
        root.dataset.theme = mode;
        try {
            window.localStorage.setItem("feeflow-theme", mode);
        } catch (error) {
            console.warn("FeeFlow could not save the theme preference.", error);
        }
        syncThemeButtons(mode);
        refreshCharts();
    };

    applyTheme(readPreference());

    try {
        const hasStarted = window.sessionStorage.getItem("feeflow-started");
        if (!hasStarted) {
            window.sessionStorage.setItem("feeflow-started", "true");
            const style = document.createElement("style");
            style.textContent = "#app-startup{position:fixed;inset:0;z-index:3000;display:grid;place-items:center;background:#f6f7fb;opacity:1;transition:opacity .18s ease;pointer-events:none}#app-startup.is-finished{opacity:0}#app-startup .startup-card{display:grid;justify-items:center;gap:15px;color:#252b43;font:600 14px Inter,system-ui,sans-serif}#app-startup .startup-mark{display:grid;width:52px;height:52px;place-items:center;border-radius:16px;background:linear-gradient(145deg,#6366f1,#4f46e5);box-shadow:0 12px 28px #5556d933;color:white;font-size:27px;font-weight:800;animation:startup-pop .45s cubic-bezier(.2,.75,.25,1) both}#app-startup .startup-track{width:140px;height:3px;overflow:hidden;border-radius:9px;background:#e4e6f3}#app-startup .startup-track:after{display:block;width:40%;height:100%;border-radius:inherit;background:linear-gradient(90deg,#6366f1,#10b981);content:'';animation:startup-progress .8s ease-in-out infinite alternate}html[data-theme=dark] #app-startup{background:#101321}html[data-theme=dark] #app-startup .startup-card{color:#e7e9f2}html[data-theme=dark] #app-startup .startup-track{background:#30364a}@media(prefers-color-scheme:dark){html[data-theme=system] #app-startup{background:#101321}html[data-theme=system] #app-startup .startup-card{color:#e7e9f2}html[data-theme=system] #app-startup .startup-track{background:#30364a}}@keyframes startup-pop{from{opacity:0;transform:scale(.88) rotate(-5deg)}to{opacity:1;transform:scale(1) rotate(0)}}@keyframes startup-progress{from{transform:translateX(-15%)}to{transform:translateX(165%)}}@media(prefers-reduced-motion:reduce){#app-startup .startup-mark,#app-startup .startup-track:after{animation:none!important}#app-startup{transition:none!important}}";
            document.head.appendChild(style);
            const overlay = document.createElement("div");
            overlay.id = "app-startup";
            overlay.setAttribute("aria-hidden", "true");
            overlay.innerHTML = '<div class="startup-card"><span class="startup-mark">F</span><span>FeeFlow</span><span class="startup-track"></span></div>';
            root.appendChild(overlay);
            const finishStartup = () => {
                overlay.classList.add("is-finished");
                window.setTimeout(() => overlay.remove(), 220);
            };
            if (document.readyState === "loading") {
                document.addEventListener("DOMContentLoaded", finishStartup, { once: true });
            } else {
                finishStartup();
            }
        }
    } catch (error) {
        console.warn("FeeFlow could not initialize its startup state.", error);
    }

    document.addEventListener("DOMContentLoaded", () => {
        syncThemeButtons(root.dataset.theme || "system");
        document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
            button.addEventListener("click", () => {
                const current = root.dataset.theme || "system";
                applyTheme(modes[(modes.indexOf(current) + 1) % modes.length]);
            });
        });
    }, { once: true });
    window.addEventListener("load", refreshCharts, { once: true });
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
        if (root.dataset.theme === "system") refreshCharts();
    });
})();
