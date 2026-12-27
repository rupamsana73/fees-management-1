document.addEventListener("DOMContentLoaded", () => {
    const sidebar = document.querySelector("[data-sidebar]");
    const backdrop = document.querySelector("[data-sidebar-backdrop]");
    const toggle = document.querySelector("[data-sidebar-toggle]");
    const collapseToggle = document.querySelector("[data-sidebar-collapse]");
    const progress = document.createElement("div");
    progress.className = "nav-progress";
    progress.setAttribute("aria-hidden", "true");
    document.body.appendChild(progress);

    const closeSidebar = () => {
        sidebar?.classList.remove("is-open");
        backdrop?.classList.remove("is-visible");
        toggle?.setAttribute("aria-expanded", "false");
    };
    const openSidebar = () => {
        sidebar?.classList.add("is-open");
        backdrop?.classList.add("is-visible");
        toggle?.setAttribute("aria-expanded", "true");
        sidebar?.querySelector("a, button")?.focus();
    };

    toggle?.setAttribute("aria-expanded", "false");
    toggle?.addEventListener("click", () => {
        if (sidebar?.classList.contains("is-open")) closeSidebar();
        else openSidebar();
    });
    backdrop?.addEventListener("click", closeSidebar);
    document.addEventListener("click", (event) => {
        document.querySelectorAll(".profile-menu[open]").forEach((menu) => {
            if (!menu.contains(event.target)) menu.removeAttribute("open");
        });
    });
    const setCollapsed = (collapsed) => {
        document.body.classList.toggle("sidebar-collapsed", collapsed);
        collapseToggle?.setAttribute("aria-expanded", String(!collapsed));
        collapseToggle?.setAttribute("aria-label", collapsed ? "Expand navigation" : "Collapse navigation");
        document.querySelectorAll(".sidebar-link").forEach((link) => {
            if (collapsed) {
                const label = link.querySelector("span")?.textContent.trim() || "Navigation item";
                link.title = label;
                link.setAttribute("aria-label", label);
            } else {
                link.removeAttribute("title");
                link.removeAttribute("aria-label");
            }
        });
    };
    if (collapseToggle) {
        try {
            setCollapsed(window.localStorage.getItem("feeflow-sidebar-collapsed") === "true");
        } catch (error) {
            console.warn("FeeFlow could not read the sidebar preference.", error);
        }
        collapseToggle.addEventListener("click", () => {
            const collapsed = !document.body.classList.contains("sidebar-collapsed");
            setCollapsed(collapsed);
            try {
                window.localStorage.setItem("feeflow-sidebar-collapsed", String(collapsed));
            } catch (error) {
                console.warn("FeeFlow could not save the sidebar preference.", error);
            }
        });
    }
    sidebar?.querySelectorAll("a").forEach((link) => link.addEventListener("click", () => {
        if (window.matchMedia("(max-width: 780px)").matches) closeSidebar();
    }));
    document.addEventListener("keydown", (event) => {
        if (event.key !== "Escape") return;
        closeSidebar();
        document.querySelectorAll(".profile-menu[open]").forEach((menu) => {
            menu.removeAttribute("open");
            menu.querySelector("summary")?.focus();
        });
    });

    document.querySelectorAll("a[href]").forEach((link) => {
        link.addEventListener("click", (event) => {
            if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
                link.target || link.hasAttribute("download")) return;
            const target = new URL(link.href, window.location.href);
            if (target.origin !== window.location.origin || target.href === window.location.href ||
                target.pathname.includes("/export/") || target.pathname.endsWith("/pdf/")) return;
            progress.classList.remove("is-complete");
            progress.classList.add("is-loading");
        });
    });
    window.addEventListener("pageshow", () => {
        progress.classList.remove("is-loading");
        progress.classList.add("is-complete");
    });

    document.querySelectorAll("form").forEach((form) => {
        if (form.matches("[data-auth-form], [data-create-student], [data-resend-form]")) return;
        form.addEventListener("submit", (event) => {
            if (form.dataset.submitting === "true") {
                event.preventDefault();
                return;
            }
            form.dataset.submitting = "true";
            form.querySelectorAll('button[type="submit"], input[type="submit"]').forEach((button) => {
                if (button.disabled) return;
                button.dataset.originalLabel = button.textContent || button.value || "";
                button.disabled = true;
                button.setAttribute("aria-busy", "true");
                if (button instanceof HTMLInputElement) button.value = button.dataset.loadingText || "Working...";
                else button.textContent = button.dataset.loadingText || "Working...";
            });
        });
    });
    window.addEventListener("pageshow", () => {
        document.querySelectorAll('form[data-submitting="true"]').forEach((form) => {
            delete form.dataset.submitting;
            form.querySelectorAll('button[aria-busy="true"], input[aria-busy="true"]').forEach((button) => {
                button.disabled = false;
                button.removeAttribute("aria-busy");
                if (button instanceof HTMLInputElement) button.value = button.dataset.originalLabel;
                else if (button.dataset.originalLabel) button.textContent = button.dataset.originalLabel;
            });
        });
    });

    const searchInput = document.querySelector("[data-table-search]");
    const tableRows = [...document.querySelectorAll("[data-student-row]")];
    searchInput?.addEventListener("input", () => {
        const query = searchInput.value.trim().toLowerCase();
        tableRows.forEach((row) => {
            row.hidden = !row.textContent.toLowerCase().includes(query);
        });
    });

    const studentSelect = document.getElementById("id_student");
    const amountInput = document.getElementById("id_amount_paid");
    const pendingPreview = document.querySelector("[data-pending-preview]");
    const updatePendingPreview = () => {
        const selected = studentSelect?.selectedOptions[0];
        const pending = Number(selected?.dataset.pending);
        const amount = Number(amountInput?.value || 0);
        if (!selected?.value || Number.isNaN(pending)) {
            if (pendingPreview) pendingPreview.textContent = "—";
            return;
        }
        if (pendingPreview) pendingPreview.textContent = Math.max(pending - amount, 0).toFixed(2);
    };
    studentSelect?.addEventListener("change", updatePendingPreview);
    amountInput?.addEventListener("input", updatePendingPreview);

    document.querySelectorAll("[data-sort-table]").forEach((table) => {
        const headers = [...table.querySelectorAll("th[data-sort-key]")];
        headers.forEach((header) => {
            header.setAttribute("aria-sort", "none");
            header.tabIndex = 0;
            header.addEventListener("click", () => {
                const index = headers.indexOf(header);
                const ascending = header.dataset.sortDirection !== "asc";
                const direction = ascending ? 1 : -1;
                headers.forEach((item) => {
                    item.dataset.sortDirection = "";
                    item.setAttribute("aria-sort", "none");
                });
                header.dataset.sortDirection = ascending ? "asc" : "desc";
                header.setAttribute("aria-sort", ascending ? "ascending" : "descending");
                const body = table.tBodies[0];
                [...body.rows].sort((a, b) => {
                    const first = a.cells[index]?.dataset.sortValue || a.cells[index]?.textContent.trim() || "";
                    const second = b.cells[index]?.dataset.sortValue || b.cells[index]?.textContent.trim() || "";
                    const numericFirst = Number(first);
                    const numericSecond = Number(second);
                    if (first !== "" && second !== "" && !Number.isNaN(numericFirst) && !Number.isNaN(numericSecond)) {
                        return (numericFirst - numericSecond) * direction;
                    }
                    return first.localeCompare(second) * direction;
                }).forEach((row) => body.appendChild(row));
            });
            header.addEventListener("keydown", (event) => {
                if (event.key !== "Enter" && event.key !== " ") return;
                event.preventDefault();
                header.click();
            });
        });
    });

    const chartColors = () => {
        const style = getComputedStyle(document.documentElement);
        return {
            indigo: style.getPropertyValue("--indigo").trim() || "#5556d9",
            teal: style.getPropertyValue("--teal").trim() || "#0e9f86",
            muted: style.getPropertyValue("--muted").trim() || "#69758b",
            line: style.getPropertyValue("--line").trim() || "#e6e9f1",
        };
    };
    const chartCanvas = document.getElementById("collectionChart");
    if (chartCanvas && window.Chart) {
        const labelsElement = document.getElementById("month-labels");
        const valuesElement = document.getElementById("month-values");
        const labels = labelsElement ? JSON.parse(labelsElement.textContent) : [];
        const values = valuesElement ? JSON.parse(valuesElement.textContent).map(Number) : [];
        const colors = chartColors();
        new Chart(chartCanvas, {
            type: "bar",
            data: { labels, datasets: [{ data: values, backgroundColor: colors.indigo, borderRadius: 7, maxBarThickness: 38 }] },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false }, tooltip: { displayColors: false, padding: 11, cornerRadius: 9 } },
                scales: {
                    x: { grid: { display: false }, ticks: { color: colors.muted, font: { family: "Inter" } } },
                    y: { beginAtZero: true, grid: { color: colors.line }, ticks: { color: colors.muted, callback: (value) => value.toLocaleString() } },
                },
            },
        });
    }
});
