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

    if (document.getElementById("monthly-payment")) {
        const byId = id => document.getElementById(id);
        const student = byId("id_student"), month = byId("id_month"), year = byId("id_year");
        const search = byId("find-student"), amount = byId("id_amount_paid");
        const options = Array.from(student.options).slice(1);
        const paid = JSON.parse(byId("paid-months").textContent);
        const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
        function refreshFee() {
            const selected = student.selectedOptions[0];
            const balance = Number(selected?.dataset.pending);
            const months = paid[student.value] || {};
            for (const option of month.options) {
                const row = months[option.value + " " + year.value];
                option.disabled = !row;
                option.textContent = option.value + (row ? (row.paid ? " — Paid" : " — Unpaid") : "");
            }
            if (student.value && (!month.value || month.selectedOptions[0]?.disabled)) {
                const available = Array.from(month.options).filter(o => !o.disabled);
                month.value = available[0]?.value || "";
            }
            const row = months[month.value + " " + year.value];
            const fee = Number(row?.amount);
            const issue = !student.value ? (student.options.length === 1 ? "No matching student" : "Select a student")
                : !row ? "No fees for this year" : row.paid ? "Already paid for this month"
                : !fee ? "Set a monthly fee first" : "";
            amount.value = fee > 0 ? fee.toFixed(2) : "";
            byId("record-fee").disabled = Boolean(issue);
            byId("fee-state").textContent = issue || month.value + " " + year.value + " · One full month";
            byId("edit-plan").hidden = !student.value;
            byId("edit-plan").href = selected?.dataset.edit || "";
            document.querySelector("[data-pending-preview]").textContent =
                student.value ? money.format(issue ? balance : balance - fee) : "—";
        }
        search.addEventListener("input", () => {
            const query = search.value.trim().toLowerCase();
            const matches = options.filter(o => o.textContent.toLowerCase().includes(query));
            student.replaceChildren(student.options[0], ...matches);
            student.value = query && matches.length === 1 ? matches[0].value : "";
            refreshFee();
        });
        [student, month, year].forEach(control => control.addEventListener("change", refreshFee));
        window.addEventListener("pageshow", refreshFee);
        refreshFee();
    }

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
